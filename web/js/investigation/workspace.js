let workspaceRequest = 0;
let staffPendingOnly = true;

async function loadStaffWorkspace({
  openFirst = false
} = {}) {
  const selectionVersion = alertSelectionVersion;
  const request = ++workspaceRequest,
    box = $("#staff-workspace");
  try {
    const {
      user
    } = await staffApi("staff/me");
    if (request !== workspaceRequest) return;
    showStaffIdentity(user);
    box.hidden = !user;
    if (!user) return;
    box.innerHTML = '<h2>Khu vực xác minh kết quả AI</h2><p role="status">Đang tải kết quả…</p>';
    let nextOffset = null;
    const data = await staffApi(`cases/review-queue?pending_only=${staffPendingOnly}`);
    if (request !== workspaceRequest) return;
    const counts = data.counts;
    box.innerHTML = `<div class="staff-workspace-heading"><div><p class="eyebrow">KHÔNG GIAN NHÂN VIÊN</p><h2>Xác minh kết quả AI</h2><p id="staff-welcome">Đã đăng nhập: <b>${esc(user.display_name)}</b> · ${esc(user.role)}</p></div><span class="surface-icon"><svg class="icon"><use href="assets/icons.svg#check"/></svg></span></div>
      <div id="staff-queue-counts"><span><b>${num(counts.ai_completed)}</b> kết quả Agent thật</span><span><b>${num(counts.pending)}</b> chờ xác minh</span><span><b>${num(counts.demo_only)}</b> cảnh báo chỉ có bản mẫu luật</span></div>
      <div class="staff-workspace-actions"><button id="staff-pending" class="chip">${staffPendingOnly ? "Xem tất cả kết quả AI" : "Chỉ xem chờ xác minh"}</button>
      <button id="staff-refresh" class="chip">Tải lại kết quả</button><button id="staff-workspace-logout" class="chip">Đăng xuất nhân viên</button></div>
      <div id="staff-result-list"></div><button id="staff-more-results" class="chip" hidden>Thêm kết quả</button>
      <p id="staff-workspace-message" role="status"></p>`;
    const append = items => {
      $("#staff-result-list").insertAdjacentHTML("beforeend", items.map(item => `<button class="item staff-result" data-review-alert="${esc(item.alert_id)}" data-review-version="${esc(item.version_id)}">
        <b>${esc(item.title || item.alert_id)}</b><span>${esc(item.alert_id)} · ${esc(reviewTime(item.created_at))}</span>
        <small>${esc(item.summary || item.verdict)} · ${esc(REVIEW_LABEL[item.review_outcome] || "Chưa xác minh")}</small></button>`).join(""));
    };
    append(data.items);
    if (!data.items.length) {
      $("#staff-result-list").innerHTML = counts.ai_completed === 0 ?
        '<p class="staff-empty">Chưa có kết quả Agent thật. Các kết quả dựng sẵn là bản mẫu luật nên chưa thể xác minh như kết quả AI. Chọn một cảnh báo bên dưới rồi bấm <b>Điều tra</b>; khi Agent hoàn thành, kết quả sẽ xuất hiện tại đây.</p><button id="staff-run-selected" class="btn">Điều tra cảnh báo đang chọn</button>' :
        '<p class="staff-empty">Không còn kết quả chờ xác minh. Bạn có thể xem tất cả kết quả AI hoặc tải lại.</p>';
      if ($("#staff-run-selected")) $("#staff-run-selected").onclick = () => {
        if (!current) {
          $("#staff-workspace-message").textContent = "Hãy chọn một cảnh báo trong danh sách bên dưới.";
          return;
        }
        if ($("#investigate").disabled) {
          $("#staff-workspace-message").textContent = "Đang tải cảnh báo hoặc Agent đang điều tra. Vui lòng chờ.";
          return;
        }
        $("#investigate").click();
        $("#cl-title").scrollIntoView({
          behavior: "smooth",
          block: "start"
        });
      };
    }
    $("#staff-result-list").onclick = async event => {
      const button = event.target.closest("[data-review-alert]");
      if (!button) return;
      alertInteractionVersion++;
      try {
        await openAlert(button.dataset.reviewAlert, null, button.dataset.reviewVersion);
        $("#verification").scrollIntoView({
          behavior: "smooth",
          block: "start"
        });
      } catch (error) {
        if (request === workspaceRequest) $("#staff-workspace-message").textContent = error.message;
      }
    };
    $("#staff-pending").onclick = () => {
      staffPendingOnly = !staffPendingOnly;
      loadStaffWorkspace();
    };
    $("#staff-refresh").onclick = () => loadStaffWorkspace();
    $("#staff-workspace-logout").onclick = async () => {
      try {
        await logoutStaff();
      } catch (error) {
        if (request === workspaceRequest) $("#staff-workspace-message").textContent = error.message;
      }
    };
    nextOffset = data.next_offset;
    $("#staff-more-results").hidden = nextOffset === null;
    $("#staff-more-results").onclick = async event => {
      event.currentTarget.disabled = true;
      try {
        const page = await staffApi(`cases/review-queue?pending_only=${staffPendingOnly}&offset=${nextOffset}`);
        if (request !== workspaceRequest) return;
        append(page.items);
        nextOffset = page.next_offset;
        $("#staff-more-results").hidden = nextOffset === null;
      } catch (error) {
        if (request === workspaceRequest) $("#staff-workspace-message").textContent = error.message;
      } finally {
        if (request === workspaceRequest) $("#staff-more-results").disabled = false;
      }
    };
    if (openFirst && data.items[0] && selectionVersion === alertSelectionVersion) {
      const item = data.items[0];
      if (current !== item.alert_id || !$("#review-version")) {
        await openAlert(item.alert_id, null, item.version_id);
      }
      if (request === workspaceRequest && current === item.alert_id) selectCasePanel("verification");
    }
  } catch (error) {
    if (request !== workspaceRequest) return;
    box.hidden = false;
    box.textContent = "Chưa tải được kết quả xác minh: " + error.message;
    const retry = document.createElement("button");
    retry.textContent = "Thử lại";
    retry.onclick = () => loadStaffWorkspace({
      openFirst
    });
    box.append(retry);
  }
}
