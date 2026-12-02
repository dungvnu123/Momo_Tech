const VERDICT = { scam: ["Lừa đảo", "Đừng chuyển tiền"], suspicious: ["Đáng ngờ", "Cần xác minh thêm"], safe: ["An toàn", "Không thấy dấu hiệu lừa"] };
// Gửi báo tin THẬT (lưu nguồn, có khoá chống gửi lặp); gắn hồ sơ thì AI điều tra tiếp — khác "Phân tích thử"
let reportKey = null;
async function submitReport() {
  const text = $("#shield-text").value.trim(), out = $("#shield-report-out"), btn = $("#shield-report");
  if (text.length < 5) { out.textContent = "Nhập nội dung tin nhắn trước."; return; }
  reportKey ||= (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()));
  btn.disabled = true;
  try {
    const r = await fetch("api/reports", { method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": reportKey },
                                           body: JSON.stringify({ text, app_id: $("#shield-app").value.trim() || null }) });
    const d = await r.json().catch(() => ({}));
    if (r.status === 401 && /nhân viên|Phiên nhân viên/.test(d.detail || "")) { staffLogin(); throw new Error("Cần đăng nhập tài khoản nhân viên"); }
    if (r.status === 401) { await askLogin(); btn.disabled = false; return submitReport(); }
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : API_ERR[r.status] || "Lỗi");
    reportKey = null;
    out.textContent = `Đã lưu báo tin ${d.report_id.slice(0, 12)}… (${d.verdict || "?"}, ${d.mode || ""}). ` + (d.note || "Đã đưa vào hàng việc AI.");
    out.insertAdjacentHTML("beforeend", unresolvedReceiversHtml(d.unresolved_receivers));
  } catch (err) { out.textContent = "Chưa gửi được: " + err.message; }
  finally { btn.disabled = false; }
}
async function shield() {
  $("#shield-go").onclick = runShield;
  $("#shield-report").onclick = submitReport;
  const container = $("#shield-samples");
  try {
    const samples = await api("shield/samples");
    container.innerHTML = samples.map((s, i) => `<button class="chip" data-i="${i}">${esc(s.label)}</button>`).join("");
    container.onclick = (e) => { const i = e.target.closest("[data-i]")?.dataset.i; if (i !== undefined && samples[i]) { $("#shield-text").value = samples[i].text; runShield(); } };
  } catch (e) {
    container.innerHTML = `<p class="muted">Chưa tải được tin mẫu. Bạn vẫn có thể nhập tin nhắn để kiểm tra. <button class="chip" id="shield-retry">Thử tải lại</button></p>`;
    $("#shield-retry").onclick = shield;
  }
}
async function runShield() {
  const button = $("#shield-go");
  if (button.disabled) return;
  const text = $("#shield-text").value.trim();
  const out = $("#shield-out"); out.classList.remove("empty");
  if (!text) { out.innerHTML = `<p class="muted">Vui lòng nhập nội dung tin nhắn cần kiểm tra.</p>`; return; }
  button.disabled = true;
  out.innerHTML = `<p class="muted">Đang phân tích…</p>`;
  try {
    const r = await api("shield/analyze", { text });
    const [t, sub] = VERDICT[r.verdict];
    const ind = r.indicators, all = [...ind.accounts.map((x) => "TK " + x), ...ind.phones.map((x) => "SĐT/ví " + x), ...ind.urls.map((x) => "Link " + x)];
    out.innerHTML = `<div class="verdict v-${r.verdict}">${t}<small>${sub}${r.reporter_is_victim ? " · người gửi có vẻ là nạn nhân" : ""}</small></div>
      ${r.times_reported ? `<p><span class="tag hot">Đã có ${Number(r.times_reported)} tin báo có dấu vết trùng</span></p>` : ""}
      ${(r.graph_memory || []).length ? `<h3>Hệ thống đã biết số này</h3><ul class="reasons">${r.graph_memory.map((m) => `<li><b>${esc(m.recipient_label || m.id)}</b>: ${m.labels.map(esc).join(" · ")}</li>`).join("")}</ul>` : ""}
      ${r.mode === "rules_fallback" ? `<p class="muted">AI tạm không phản hồi — kết quả từ bộ luật dự phòng.</p>` : ""}
      <h3>Vì sao</h3><ul class="reasons">${r.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      ${all.length ? `<h3>Dấu vết trích được</h3><p>${all.map((x) => `<span class="tag">${esc(x)}</span>`).join("")}</p>` : ""}
      ${unresolvedReceiversHtml(r.unresolved_receivers)}
      ${r.unresolved_receivers?.length ? '<button type="button" class="chip" id="shield-clarify">Bổ sung ngân hàng hoặc ví vào nội dung</button>' : ""}
      <div class="advice">${esc(r.advice)}</div>`;
    const clarify = $("#shield-clarify");
    if (clarify) clarify.onclick = () => {
      const input = $("#shield-text"), number = r.unresolved_receivers[0].raw;
      const position = input.value.indexOf(number);
      const caret = position < 0 ? input.value.length : position + number.length;
      input.focus();
      input.setSelectionRange(caret, caret);
    };
  } catch (e) { out.innerHTML = `<p class="muted">Chưa phân tích được: ${esc(e.message)}</p>`; }
  finally { button.disabled = false; }
}
