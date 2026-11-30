// Kho chỉ báo: tra tài khoản/SĐT/URL từ tin báo, xem nguồn + lịch sử, duyệt/thu hồi theo quyền.
// Tách 3 lớp: số tin báo (nguồn) · AI (đã ở màn điều tra) · trạng thái do NGƯỜI xác minh.
const KST = {
  unverified: ["Chưa xác minh", ""],
  verified: ["Đã xác minh", "hot"],
  rejected: ["Bác bỏ", ""],
  expired: ["Hết hiệu lực", ""]
};
const IND_KIND = { account: "Tài khoản", number: "Dãy số", phone: "SĐT", url: "Link" };
// "phone:0926…" → nhãn loại + giá trị; account:BANK:SỐ giữ phần sau loại.
const indLabel = (ind) => {
  const i = ind.indexOf(":");
  const kind = IND_KIND[ind.slice(0, i)];
  return kind ? `<span class="ind-kind">${kind}</span>${esc(ind.slice(i + 1))}` : esc(ind);
};
let kCursor = "";
async function knowledge(more) {
  if (!more) {
    $("#k-go").onclick = () => knowledge();
    $("#k-status").onchange = () => knowledge();
    $("#k-more").onclick = () => knowledge(true);
  }
  const p = new URLSearchParams({
    limit: 30,
    q: $("#k-q").value.trim(),
    status: $("#k-status").value
  });
  if (more && kCursor) p.set("cursor", kCursor);
  const r = await api("knowledge/indicators?" + p);
  kCursor = r.next_cursor || "";
  const html = r.items.map((i) => `<button class="item" data-ind="${esc(i.indicator)}">
      <div class="row"><b>${indLabel(i.indicator)}</b><span class="tag ${KST[i.status][1]}">${KST[i.status][0]}</span></div>
      <small>${i.n_reports} tin báo · thấy đầu ${esc(i.first_seen.slice(0, 10))} · gần nhất ${esc(i.last_seen.slice(0, 10))}
        · ${i.scope === "exact" ? "đúng ngân hàng" : "<b>chưa rõ ngân hàng</b>"}</small></button>`).join("");
  if (more) $("#k-list").insertAdjacentHTML("beforeend", html);
  else $("#k-list").innerHTML = html || `<p class="muted">Không có chỉ báo khớp.</p>`;
  $("#k-more").hidden = !r.has_more;
}
$("#k-list").onclick = async (e) => {
  const b = e.target.closest("[data-ind]");
  if (!b) return;
  const d = await api("knowledge/indicators/" + encodeURIComponent(b.dataset.ind) + "/detail");
  $("#k-detail").classList.remove("empty");
  $("#k-detail").innerHTML = `<h3>${indLabel(d.indicator)}</h3>
    <p><span class="tag ${KST[d.status][1]}">${KST[d.status][0]}</span> · ${d.n_reports} tin báo · phiên bản ${d.version}
      ${d.updated_by ? ` · ${esc(d.updated_by)} ${esc((d.updated_at || "").slice(0, 16))}` : ""}</p>
    <p class="muted">${d.indicator.startsWith("account:") ? "Định danh chuẩn có ngân hàng." : "Tin báo cũ chỉ có dãy số — chưa xác định đúng ngân hàng/người nhận."}
      Nhiều người báo KHÔNG tự thành “đã xác minh”. Bác bỏ / hết hiệu lực → lần tra cứu sau không còn tính các tin báo này.</p>
    <div class="rv-form"><select id="k-new">${Object.entries(KST).map(([k, v]) => `<option value="${k}">${v[0]}</option>`).join("")}</select>
      <input id="k-reason" placeholder="Lý do (bắt buộc)" maxlength="1000"><button class="btn" id="k-save">Lưu</button></div>
    <p class="muted small">Đổi trạng thái cần đăng nhập nhân viên (người duyệt / quản trị).</p><p id="k-err" class="err" hidden></p>
    <h4>Lịch sử</h4>${d.history.length ? `<ul>${d.history.map((h) => `<li>${KST[h.status][0]} — ${esc(h.reason)} <small class="muted">${esc(h.actor)} · ${esc(h.at.slice(0, 16))}</small></li>`).join("")}</ul>` : `<p class="muted">Chưa ai xét.</p>`}`;
  $("#k-save")?.addEventListener("click", async () => {
    try {
      const r = await staffWrite("knowledge/indicators/" + encodeURIComponent(d.indicator) + "/reviews", {
        status: $("#k-new").value,
        reason: $("#k-reason").value.trim(),
        expected_version: d.version
      });
      b.click();
      knowledge();
      if (r.warned_customers) alert(`Đã gửi cảnh báo chủ động tới ${r.warned_customers} khách từng lưu số hoặc chuyển tiền tới chỉ báo này.`);
    } catch (err) {
      $("#k-err").hidden = false;
      $("#k-err").textContent = err.message;
    }
  });
};
