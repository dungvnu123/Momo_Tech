// Thiên La là trợ lý: chỉ cảnh báo + đánh dấu, KHÁCH tự quyết. hold = rủi ro cao (khuyên huỷ), không giữ tiền.
const DEC = { hold: ["Rủi ro cao", "v-hold"], warn: ["Cảnh báo trước khi chuyển", "v-warn"], allow: ["Chuyển thành công", "v-allow"] };
let PENDING_TX;
function txBody(confirm) {
  return { to_type: document.querySelector("[name=to_type]:checked").value, to_id: digits($("#tx-id").value), to_bank: $("#tx-bank").value.trim() || "MoMo",
           to_name: $("#tx-name").value.trim(), amount: Number(digits($("#tx-amt").value)), note: $("#tx-note").value.trim(),
           save_contact: $("#tx-save").checked, confirm };
}
// Số người đã báo tài khoản nhận — đặt lên đầu cho khách thấy ngay.
// exact = khớp đúng ngân hàng/loại; unscoped = chỉ trùng dãy số (tin báo không ghi ngân hàng) → nói rõ, không thổi phồng.
const reportBadge = (exact, unscoped) => exact > 0 ? `<p class="report-badge">⚠ <b>${Number(exact)}</b> người đã báo lừa đảo tài khoản này</p>`
  : unscoped > 0 ? `<p class="report-badge">⚠ <b>${Number(unscoped)}</b> tin báo lừa đảo trùng dãy số này <small>(chưa rõ ngân hàng)</small></p>` : "";
async function sendTx(body, btn) {
  try {
    const r = await payApi("transfer", body, btn), [t, cls] = DEC[r.decision];
    PENDING_TX = r.needs_confirm ? { ...body, confirm: true, save_contact: false, intent_id: r.intent_id } : null;
    const coachedAsked = r.needs_confirm && body.coached;   // khách đã nói có người hướng dẫn → chỉ còn huỷ / tự chịu
    const title = r.needs_confirm ? (r.decision === "hold" ? "Rủi ro cao — nên huỷ" : "Khoan đã!")
                : r.flagged ? "Đã chuyển · đánh dấu rủi ro cao" : "Chuyển thành công";
    $("#r-box").innerHTML = `<div class="verdict ${r.status === "done" && !r.flagged ? "v-allow" : cls}"><h2>${title}</h2>
        ${reportBadge(r.context?.times_reported, r.context?.unscoped_report_count)}
        ${r.message_for_customer ? `<p>${esc(r.message_for_customer)}</p>` : ""}
        ${(r.scenario_checks || []).length ? `<div class="card"><b>Bạn nên biết</b><ul class="reasons">${r.scenario_checks.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${r.reasons.length ? `<ul class="reasons">${r.reasons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${r.flagged ? "<p><b>Giao dịch đã được đánh dấu rủi ro cao.</b> Đội rủi ro đã nhận cảnh báo. Nếu bạn bị lừa, liên hệ ngay tổng đài chính thức và ngân hàng nhận.</p>" : ""}
        <p class="score">Thiên La chấm rủi ro <b>${r.risk_score}/100</b> trong ${r.latency_ms} ms · ${esc(r.mode || "")}</p></div>
      ${coachedAsked ? `<div class="card"><b>Bạn vẫn là người quyết định.</b>
          <div class="row2"><button class="btn" data-go="home">Huỷ giao dịch (khuyên dùng)</button><button class="btn ghost danger" id="r-force">Vẫn chuyển — tôi tự chịu rủi ro</button></div></div>`
        : r.needs_confirm ? `<div class="card"><b>Có ai đang gọi điện / nhắn tin hướng dẫn bạn chuyển khoản này không?</b>
          <div class="row2"><button class="btn danger" id="r-coached">Có, có người hướng dẫn</button><button class="btn ghost" id="r-force">Không, tôi tự chuyển</button></div>
          <button class="btn ghost" data-go="home">Huỷ giao dịch</button></div>`
        : `<button class="btn" data-go="home">Về trang chủ</button>`}`;
    go("result");
    $("#r-force")?.addEventListener("click", (e) => sendTx(PENDING_TX, e.currentTarget));
    // "Có" → hỏi lại máy chủ ở mức rủi ro cao (chưa chuyển), khách quyết ở màn sau
    $("#r-coached")?.addEventListener("click", (e) => sendTx({ ...body, confirm: false, save_contact: false, coached: true }, e.currentTarget));
  } catch (err) { alert(err.message); }
}
$("#tx-look").onclick = async () => {
  const box = $("#tx-look-r");
  try {
    const r = await api("lookup?to_id=" + encodeURIComponent(digits($("#tx-id").value)) + "&to_type=" + encodeURIComponent(document.querySelector("[name=to_type]:checked").value) + "&to_bank=" + encodeURIComponent($("#tx-bank").value.trim()));
    box.innerHTML = r.risky ? `<div class="verdict v-hold"><b>Cảnh báo người nhận</b>${reportBadge(r.exact_report_count, r.unscoped_report_count)}<ul class="reasons">${r.labels.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`
                            : `<p class="score">Chưa có dữ liệu xấu về người nhận này — vẫn cần chắc chắn bạn biết họ.</p>`;
  } catch (err) { box.textContent = err.message; }
};
$("#tx-form").onsubmit = (e) => { e.preventDefault(); sendTx(txBody(false), e.submitter); };
