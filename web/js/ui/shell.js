const PAGE_INFO = {
  overview: ["Tổng quan", "Tổng quan hệ thống", "Theo dõi tín hiệu, kết nối bằng chứng và xử lý nghi vấn."],
  shield: ["Lá chắn tin báo", "Kiểm tra & tiếp nhận tin báo", "Phân tích nội dung đáng ngờ và giữ lại nguồn để đối chiếu."],
  transfer: ["Giám sát giao dịch", "Giám sát giao dịch", "Đánh giá ngữ cảnh chuyển tiền, hiểu dấu hiệu và hướng xử lý."],
  net: ["Điều tra & xác minh", "Điều tra & xác minh", "Từ cảnh báo tới bằng chứng, nhận định AI và kết quả kiểm tra."],
  knowledge: ["Kho chỉ báo", "Kho chỉ báo rủi ro", "Tra cứu dấu vết, đối chiếu nguồn và quản lý trạng thái xác minh."],
};

function closeSidebar() {
  document.body.classList.remove("nav-open");
  $("#sidebar-toggle").setAttribute("aria-expanded", "false");
  $("#sidebar-backdrop").hidden = true;
}

function updateShell(tab) {
  const [label, title, description] = PAGE_INFO[tab];
  $("#breadcrumb-current").textContent = label;
  $("#page-title").textContent = title;
  $("#page-description").textContent = description;
  $("#shell-message").hidden = true;
  document.title = `${label} · Thiên La`;
  closeSidebar();
}

$("#sidebar-toggle").onclick = () => {
  const open = document.body.classList.toggle("nav-open");
  $("#sidebar-toggle").setAttribute("aria-expanded", String(open));
  $("#sidebar-backdrop").hidden = !open;
  if (open) $(".tabs button.on").focus();
};
$("#sidebar-backdrop").onclick = closeSidebar;
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && document.body.classList.contains("nav-open")) {
    closeSidebar();
    $("#sidebar-toggle").focus();
  }
});
document.addEventListener("click", event => {
  const button = event.target.closest("[data-navigate]");
  if (button) show(button.dataset.navigate);
});
$(".tabs").addEventListener("keydown", event => {
  const buttons = [...document.querySelectorAll(".tabs button")];
  const index = buttons.indexOf(document.activeElement);
  if (index < 0 || !["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 :
    (index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length;
  buttons[next].focus();
  show(buttons[next].dataset.tab);
});
$("#global-search-form").onsubmit = async event => {
  event.preventDefault();
  const query = $("#global-search").value.trim();
  if (!query) return;
  try {
    if (!await show("net")) throw new Error("Chưa mở được hàng đợi. Hãy đăng nhập hoặc thử lại.");
    F.q = query;
    $("#f-q").value = query;
    await loadAlerts(true);
    $("#alert-list").scrollIntoView({
      block: "start",
      behavior: "smooth"
    });
  } catch (error) {
    $("#shell-message").textContent = error.message;
    $("#shell-message").hidden = false;
  }
};
$("#current-date").textContent = new Intl.DateTimeFormat("vi-VN", {
  timeZone: VI_TIME_ZONE,
  weekday: "short",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
}).format(new Date());
readOverview().then(renderSystemStatus).catch(() => {
  $("#mode").textContent = "Chưa kết nối";
  $("#mode").title = "Chưa đọc được trạng thái hệ thống. Bạn có thể tải lại trang.";
});
