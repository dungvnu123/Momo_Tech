const loaded = {};
const loading = {};

function show(tab) {
  updateShell(tab);
  document.querySelectorAll(".tabs button").forEach((b) => {
    const selected = b.dataset.tab === tab;
    b.classList.toggle("on", selected);
    b.setAttribute("aria-selected", String(selected));
    b.tabIndex = selected ? 0 : -1;
  });
  document.querySelectorAll(".tab").forEach((s) => s.classList.toggle("on", s.id === tab));
  if (!loaded[tab]) { // tải lần đầu lỗi → bỏ cờ + hiện nút thử lại (không kẹt ở màn trống)
    loaded[tab] = true;
    loading[tab] = Promise.resolve().then(() => ({
      overview,
      shield,
      transfer,
      net,
      knowledge
    })[tab]()).then(() => true).catch((err) => {
      loaded[tab] = false;
      const box = document.getElementById(tab);
      box.querySelector(".tab-load-error")?.remove();
      box.insertAdjacentHTML("afterbegin", `<p class="load-error tab-load-error">Không tải được: ${esc(err.message)} <button class="btn ghost">Thử lại</button></p>`);
      box.querySelector(".tab-load-error button").onclick = () => {
        box.querySelector(".tab-load-error").remove();
        show(tab);
      };
      return false;
    });
  }
  try {
    localStorage.setItem("tab", tab);
  } catch {}
  return loading[tab] || Promise.resolve(true);
}
document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => show(b.dataset.tab)));
