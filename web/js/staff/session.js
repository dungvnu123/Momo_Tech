let staffUser = null;
let staffSessionVersion = 0;

async function staffApi(path, body) {
  const response = await fetch("api/" + path, {
    ...(body ? {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify(body)
    } : {}),
    signal: AbortSignal.timeout(30000),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Không thực hiện được; kiểm tra nội dung và quyền nhân viên");
  return data;
}

function showStaffIdentity(user) {
  staffUser = user;
  $("#staff-identity").textContent = user ? user.display_name : "Nhân viên xác minh";
  $("#staff-login-open .avatar").textContent = user ? user.display_name.trim().split(/\s+/).slice(-2).map(part => part[0]).join("").toUpperCase() : "NV";
  $("#staff-login-open").title = user ? "Mở khu vực xác minh kết quả AI" : "Đăng nhập nhân viên";
  if (user) $("#logout").hidden = false;
}

async function openStaffWorkspace(alertId = null) {
  const interactionVersion = alertInteractionVersion;
  const session = await staffApi("staff/me");
  if (!session.user) throw new Error("Phiên nhân viên không còn hiệu lực. Hãy đăng nhập lại bằng cùng địa chỉ website.");
  showStaffIdentity(session.user);
  await show("net");
  await loadStaffWorkspace({
    openFirst: !alertId && interactionVersion === alertInteractionVersion
  });
  if (alertId && interactionVersion === alertInteractionVersion) {
    await loadVerification(alertId);
    selectCasePanel("verification");
  }
  $("#staff-workspace").scrollIntoView({
    behavior: "smooth",
    block: "start"
  });
}

function staffLogin(alertId = null, {
  onSuccess,
  onCancel
} = {}) {
  const dialog = $("#staff-login");
  dialog.oncancel = () => onCancel?.();
  $("#staff-login-close").onclick = () => {
    dialog.close();
    onCancel?.();
  };
  $("#staff-login-error").textContent = "";
  $("#staff-login-form").onsubmit = async (event) => {
    event.preventDefault();
    const button = $("#staff-login-submit");
    button.disabled = true;
    try {
      const {
        user
      } = await staffApi("staff/login", {
        username: $("#staff-username").value,
        password: $("#staff-password").value
      });
      $("#staff-password").value = "";
      staffSessionVersion++;
      showStaffIdentity(user);
      dialog.close();
      onSuccess?.();
      await openStaffWorkspace(alertId);
    } catch (error) {
      if (dialog.open) $("#staff-login-error").textContent = error.message;
      else {
        $("#staff-workspace").hidden = false;
        $("#staff-workspace").textContent = "Đã đăng nhập, nhưng chưa tải được khu vực xác minh: " + error.message;
      }
    } finally {
      button.disabled = false;
    }
  };
  dialog.showModal();
}

async function logoutStaff() {
  await staffApi("staff/logout", {});
  staffSessionVersion++;
  workspaceRequest++;
  showStaffIdentity(null);
  $("#staff-workspace").hidden = true;
  if (current) await loadVerification(current);
}

$("#staff-login-open").onclick = () => {
  if (staffUser) openStaffWorkspace().catch(error => {
    $("#staff-workspace").textContent = error.message;
  });
  else staffLogin();
};
document.addEventListener("DOMContentLoaded", () => {
  const version = staffSessionVersion;
  staffApi("staff/me").then(({
    user
  }) => {
    if (version === staffSessionVersion) showStaffIdentity(user);
  }).catch(() => {});
});
