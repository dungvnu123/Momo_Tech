// path: web/js/huong-dan.js — tách khỏi trang vì CSP script-src 'self' chặn script nội tuyến.
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ROLE = { viewer: "người xem", investigator: "điều tra viên", reviewer: "người duyệt", admin: "quản trị" };
Promise.all([fetch("api/me").then((r) => r.json()).catch(() => ({})), fetch("api/khach/demo").then((r) => (r.ok ? r.json() : [])).catch(() => [])]).then(([m, k]) => {
  let html = "";
  if (m.demo_accounts) {
    html += `<b>Màn đội rủi ro</b> (<a href="./">trang chính</a>) — mật khẩu chung: <code>${esc(m.demo_password)}</code> (chế độ demo tự đăng nhập)<br>`
      + `<b>Nhân viên xác minh</b> (nút góc trên) — cùng mật khẩu:<ul>`
      + m.demo_accounts.map((a) => `<li><code>${esc(a.user)}</code> — ${ROLE[a.role]}</li>`).join("") + "</ul>";
  }
  if (k.length) {
    html += `<b>App ví khách</b> (<a href="vi/">/vi/</a>)${k[0].pin ? ` — PIN: <code>${esc(k[0].pin)}</code>` : ""}<ul>`
      + k.map((x) => `<li><code>${esc(x.phone)}</code> · ${esc(x.name)}${x.scenario ? ` — <small>${esc(x.scenario)}</small>` : ""}</li>`).join("") + "</ul>";
  }
  document.getElementById("acc").innerHTML = html || "Máy chủ không ở chế độ demo — hỏi quản trị để được cấp tài khoản.";
});
