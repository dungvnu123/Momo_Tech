// Trạng thái nghiệp vụ + phân công vụ việc (có version chống ghi đè). Xác minh kết quả Agent: review.js (khung "Xác minh").
// Ghi cần đăng nhập NHÂN VIÊN (reviewer/admin) — 401 thì mở hộp đăng nhập nhân viên; backend tự chặn quyền.
const WF = { open: "Mới", in_review: "Đang xử lý", needs_information: "Cần thêm thông tin", closed: "Đã đóng" };
let WFV = 0;
async function loadWorkflow(id) {
  const box = $("#workflow");
  try {
    const [w, staff] = await Promise.all([api(`cases/${id}/workflow`), api("assignees").catch(() => [])]);
    if (current !== id) return;
    WFV = w.version;
    box.innerHTML = `<h3>Trạng thái vụ việc <small class="muted">· độc lập với nhận định AI</small></h3>
      <p><b>${WF[w.status]}</b>${w.assignee ? ` · phụ trách <b>${esc(w.assignee)}</b>` : " · chưa phân công"}
        <small class="muted">· phiên bản ${w.version}${w.updated_by ? ` · ${esc(w.updated_by)} ${esc((w.updated_at || "").slice(0, 16))}` : ""}</small></p>
      <div class="wf-form">
        <select id="wf-status">${Object.entries(WF).map(([k, v]) => `<option value="${k}" ${k === w.status ? "selected" : ""}>${v}</option>`).join("")}</select>
        <select id="wf-assignee"><option value="">— chưa phân công —</option>${staff.map((s) => `<option value="${esc(s.username)}" ${s.username === w.assignee ? "selected" : ""}>${esc(s.display_name)}</option>`).join("")}</select>
        <input id="wf-reason" placeholder="Ghi chú thay đổi" maxlength="500"><button class="btn ghost" id="wf-save">Lưu</button></div>
      <p id="wf-err" class="err" hidden></p>
      ${w.history.length ? `<details><summary>Lịch sử trạng thái (${w.history.length})</summary><ul>${w.history.map((h) => `<li>v${h.version} · ${WF[h.status]}${h.assignee ? " · " + esc(h.assignee) : ""} — ${esc(h.actor)} ${esc(h.at.slice(0, 16))}${h.reason ? " · " + esc(h.reason) : ""}</li>`).join("")}</ul></details>` : ""}`;
    $("#wf-save").onclick = () => saveWorkflow(id);
  } catch (err) { box.innerHTML = `<p class="load-error">Không tải được trạng thái vụ việc: ${esc(err.message)}</p>`; }
}
// Ghi bằng phiên NHÂN VIÊN: không đi qua api() (api() xử lý 401 = đăng nhập đội rủi ro)
async function staffWrite(path, body, method = "POST") {
  const r = await fetch("api/" + path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
                                         signal: AbortSignal.timeout(30000) });
  const d = await r.json().catch(() => ({}));
  if (r.status === 401) { staffLogin(); throw new Error("Cần đăng nhập tài khoản nhân viên (nút “Nhân viên xác minh”)"); }
  if (!r.ok) throw Object.assign(new Error(typeof d.detail === "string" ? d.detail : API_ERR[r.status] || "Lỗi"), { status: r.status });
  return d;
}
async function saveWorkflow(id) {
  try {
    await staffWrite(`cases/${id}/workflow`, { expected_version: WFV, status: $("#wf-status").value, assignee: $("#wf-assignee").value,
                                               reason: $("#wf-reason").value.trim() }, "PATCH");
    loadWorkflow(id);
  } catch (err) { $("#wf-err").hidden = false; $("#wf-err").textContent = err.message; if (err.status === 409) loadWorkflow(id); }
}
// Ghi chú tài khoản nhân viên dùng thử trong hộp đăng nhập nhân viên — chỉ khi server bật chế độ demo
fetch("api/me").then((r) => r.json()).then((m) => {
  if (!m.demo_accounts) return;
  const hint = $("#staff-login-hint");
  hint.hidden = false;
  hint.innerHTML = `<b>Tài khoản dùng thử</b> (mật khẩu: <code>${esc(m.demo_password)}</code>) — bấm để điền: `
    + m.demo_accounts.map((a) => `<button type="button" class="chip" data-user="${esc(a.user)}">${esc(a.user)} · ${esc(a.role)}</button>`).join("");
  hint.onclick = (e) => {
    const b = e.target.closest("[data-user]"); if (!b) return;
    $("#staff-username").value = b.dataset.user; $("#staff-password").value = m.demo_password;
  };
}).catch(() => {});
