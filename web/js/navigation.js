const loaded = {};
const loading = {};
function show(tab) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  document.querySelectorAll(".tab").forEach((s) => s.classList.toggle("on", s.id === tab));
  if (!loaded[tab]) {   // tải lần đầu lỗi → bỏ cờ + hiện nút thử lại (không kẹt ở màn trống)
    loaded[tab] = true;
    loading[tab] = Promise.resolve().then(() => ({ overview, shield, transfer, net, knowledge })[tab]()).then(() => true).catch((err) => {
      loaded[tab] = false;
      const box = document.getElementById(tab);
      box.querySelector(".load-error")?.remove();
      box.insertAdjacentHTML("afterbegin", `<p class="load-error">Không tải được: ${esc(err.message)} <button class="btn ghost">Thử lại</button></p>`);
      box.querySelector(".load-error button").onclick = () => { box.querySelector(".load-error").remove(); show(tab); };
      return false;
    });
  }
  try { localStorage.setItem("tab", tab); } catch {}
  return loading[tab] || Promise.resolve(true);
}
document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => show(b.dataset.tab)));
