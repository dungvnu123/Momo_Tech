let loginWait = null, ME = {};
const ROLE_VI = { viewer: "người xem", investigator: "điều tra viên", reviewer: "người duyệt", admin: "quản trị" };
const can = (role) => ["viewer", "investigator", "reviewer", "admin"].indexOf(ME.role) >= ["viewer", "investigator", "reviewer", "admin"].indexOf(role);
let manualOnly = false;
try { manualOnly = sessionStorage.getItem("tl-manual") === "1"; } catch {}
function askLogin() {
  if (loginWait) return loginWait;
  // Chế độ demo (DEMO_AUTOFILL): tự đăng nhập bằng mật khẩu chung (quản trị) — trừ khi vừa bấm "Đổi tài khoản"
  loginWait = fetch("api/me").then((r) => r.json()).then(async (m) => {
    if (!m.demo_password || manualOnly) return manualLogin(m);
    await api("login", { password: m.demo_password }, true);
    loginWait = null; await refreshMe();
  }).catch((e) => { loginWait = null; throw e; });
  return loginWait;
}
function manualLogin(m = {}) {
  const dlg = $("#login");
  // Ghi chú tài khoản dùng thử — chỉ khi server bật chế độ demo (không ghi cứng trong HTML)
  if (m.demo_accounts) {
    $("#login-hint").hidden = false;
    $("#login-hint").innerHTML = `<b>Tài khoản dùng thử</b> (mật khẩu: <code>${esc(m.demo_password)}</code>) — bấm để điền:<br>`
      + m.demo_accounts.map((a) => `<button type="button" class="chip" data-user="${esc(a.user)}">${esc(a.user)} · ${ROLE_VI[a.role]}</button>`).join("")
      + `<button type="button" class="chip" data-user="">(để trống) · mật khẩu chung = quản trị</button>`;
    $("#login-hint").onclick = (e) => {
      const b = e.target.closest("[data-user]"); if (!b) return;
      $("#login-user").value = b.dataset.user; $("#login-pw").value = m.demo_password;
    };
  }
  loginWait = new Promise((resolve, reject) => {
    dlg.oncancel = () => { loginWait = null; reject(new Error("Cần đăng nhập để xem phần này")); };   // Esc = huỷ, không treo
    $("#login-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("login", { username: $("#login-user").value.trim().toLowerCase(), password: $("#login-pw").value }, true);
        $("#login-pw").value = ""; $("#login-err").hidden = true; dlg.close();
        try { sessionStorage.removeItem("tl-manual"); } catch {}
        loginWait = null; await refreshMe(); resolve();
      } catch (err) { $("#login-err").hidden = false; $("#login-err").textContent = err.message; }
    };
  });
  dlg.showModal();
  return loginWait;
}
async function refreshMe() {
  ME = await api("me").catch(() => ({}));
  $("#logout").hidden = !(ME.auth_required && ME.logged_in);
  $("#whoami").textContent = ME.logged_in ? `${ME.user} · ${ROLE_VI[ME.role] || ME.role}` : "";
  document.body.dataset.role = ME.role || "";
}
$("#logout").onclick = async () => {   // đổi tài khoản: lần sau hiện hộp đăng nhập thay vì tự vào bằng quản trị
  try { sessionStorage.setItem("tl-manual", "1"); } catch {}
  await api("logout", {}); location.reload();
};
refreshMe();
