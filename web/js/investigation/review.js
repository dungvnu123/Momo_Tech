// Xử lý vụ việc: trạng thái nghiệp vụ + phân công (có version), review của người (bất biến), lịch sử.
// Tách bạch: phần trên là AI ĐỀ NGHỊ (chưa xác minh); phần này là NGƯỜI xác minh. Nút ẩn theo vai trò — backend vẫn tự chặn.
const WF = { open: "Mới", in_review: "Đang xử lý", needs_information: "Cần thêm thông tin", closed: "Đã đóng" };
const DEC = { confirmed_risk: "Xác minh có rủi ro", false_positive: "Cảnh báo sai", needs_information: "Cần thêm thông tin" };
let WFV = 0;
async function loadReview(id) {
  const box = $("#review");
  try {
    const [w, rv, staff, rs] = await Promise.all([api(`cases/${id}/workflow`), api(`cases/${id}/reviews`), api("staff").catch(() => []),
                                                 api(`alerts/${id}/investigation-runs`).catch(() => [])]);
    if (current !== id) return;
    WFV = w.version;
    const lastRun = rs.find((r) => r.status === "completed");
    box.innerHTML = `<h3>Người xử lý <small class="muted">· độc lập với nhận định AI</small></h3>
      <p>Trạng thái <b>${WF[w.status]}</b>${w.assignee ? ` · phụ trách <b>${esc(w.assignee)}</b>` : " · chưa phân công"}
        <small class="muted">· phiên bản ${w.version}${w.updated_by ? ` · ${esc(w.updated_by)} ${esc((w.updated_at || "").slice(0, 16))}` : ""}</small></p>
      ${can("investigator") ? `<div class="wf-form">
        <select id="wf-status">${Object.entries(WF).map(([k, v]) => `<option value="${k}" ${k === w.status ? "selected" : ""}>${v}</option>`).join("")}</select>
        <select id="wf-assignee"><option value="">— chưa phân công —</option>${staff.map((s) => `<option value="${esc(s.username)}" ${s.username === w.assignee ? "selected" : ""}>${esc(s.display_name)} (${ROLE_VI[s.role]})</option>`).join("")}</select>
        <input id="wf-reason" placeholder="Ghi chú thay đổi" maxlength="500"><button class="btn ghost" id="wf-save">Lưu</button></div>` : ""}
      ${can("reviewer") ? `<div class="rv-form"><b>Ghi kết quả xác minh</b>${lastRun ? ` <small class="muted">— gắn phiên điều tra ${fmtTs(lastRun.created_at.replace(" ", "T"))}</small>` : ""}
        <select id="rv-decision">${Object.entries(DEC).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
        <textarea id="rv-reason" rows="2" maxlength="2000" placeholder="Lý do (bắt buộc) — đã kiểm tra gì, ở đâu"></textarea>
        <input id="rv-evidence" placeholder="Mã bằng chứng, cách nhau dấu phẩy (vd transfers:CK00001)">
        <button class="btn" id="rv-save" data-run="${lastRun ? lastRun.run_id : ""}">Ghi xác minh</button></div>` : ""}
      <p id="rv-err" class="err" hidden></p>
      <h4>Lịch sử xác minh</h4>
      ${rv.length ? `<ul class="reviews">${rv.map((r) => `<li><b>${DEC[r.decision]}</b> — ${esc(r.reason)}<br><small class="muted">${esc(r.actor)} (${ROLE_VI[r.role] || r.role}) · ${esc(r.created_at.slice(0, 16))}${r.run_id ? " · phiên " + esc(r.run_id.slice(0, 10)) : ""}${r.evidence_ids.length ? " · " + r.evidence_ids.map(esc).join(", ") : ""}</small></li>`).join("")}</ul>` : `<p class="muted">Chưa có ai xác minh vụ này.</p>`}
      ${w.history.length ? `<details><summary>Lịch sử trạng thái (${w.history.length})</summary><ul>${w.history.map((h) => `<li>v${h.version} · ${WF[h.status]}${h.assignee ? " · " + esc(h.assignee) : ""} — ${esc(h.actor)} ${esc(h.at.slice(0, 16))}${h.reason ? " · " + esc(h.reason) : ""}</li>`).join("")}</ul></details>` : ""}`;
    $("#wf-save")?.addEventListener("click", () => saveWorkflow(id));
    $("#rv-save")?.addEventListener("click", (e) => saveReview(id, e.currentTarget));
  } catch (err) { box.innerHTML = `<p class="load-error">Không tải được phần xử lý vụ việc: ${esc(err.message)}</p>`; }
}
async function saveWorkflow(id) {
  try {
    await api(`cases/${id}/workflow`, { expected_version: WFV, status: $("#wf-status").value, assignee: $("#wf-assignee").value,
                                        reason: $("#wf-reason").value.trim() }, false, 30000, "PATCH");
    loadReview(id);
  } catch (err) { $("#rv-err").hidden = false; $("#rv-err").textContent = err.message; if (err.status === 409) loadReview(id); }
}
async function saveReview(id, btn) {
  btn.disabled = true;
  try {
    await api(`cases/${id}/reviews`, { decision: $("#rv-decision").value, reason: $("#rv-reason").value.trim(), run_id: btn.dataset.run || null,
                                       evidence_ids: $("#rv-evidence").value.split(",").map((x) => x.trim()).filter(Boolean) });
    loadReview(id);
  } catch (err) { btn.disabled = false; $("#rv-err").hidden = false; $("#rv-err").textContent = err.message; }
}
