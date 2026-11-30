// Chế độ demo (DEMO_AUTOFILL=1): ghi chú tài khoản khách dùng thử, bấm để đăng nhập. Không bật demo → API trả 404, không hiện gì.
let DEMO = [];
fetch("../api/khach/demo").then((r) => (r.ok ? r.json() : [])).then((d) => {
  DEMO = d;
  if (!d.length) return;
  $("#demo-phones").hidden = false;
  $("#demo-phones").innerHTML = `<p class="muted small">Tài khoản dùng thử${d[0].pin ? ` — PIN <code>${esc(d[0].pin)}</code>` : ""}: bấm 1 khách để đăng nhập luôn.</p>`
    + d.map((x, i) => `<a href="#" class="persona" data-i="${i}"><b>${esc(x.name)}</b> · ${esc(x.phone)}<small>${esc(x.scenario || "")}</small></a>`).join("");
}).catch(() => {});
$("#demo-phones").onclick = (e) => {
  const a = e.target.closest("[data-i]"); if (!a) return;
  e.preventDefault();
  const x = DEMO[a.dataset.i];
  $("#l-phone").value = x.phone;
  if (x.pin) { $("#l-pin").value = x.pin; $("#login-form").requestSubmit(); } else $("#l-pin").focus();
};
$("#login-form").onsubmit = async (e) => {
  e.preventDefault();
  try { await api("login", { phone: digits($("#l-phone").value), pin: digits($("#l-pin").value) }); $("#l-pin").value = ""; $("#l-err").hidden = true; go("home"); }
  catch (err) { $("#l-err").hidden = false; $("#l-err").textContent = err.message; }
};
$("#logout").onclick = async () => { await api("logout", {}); go("login"); };
