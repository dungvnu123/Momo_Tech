$("#login-form").onsubmit = async (e) => {
  e.preventDefault();
  try { await api("login", { phone: digits($("#l-phone").value), pin: digits($("#l-pin").value) }); $("#l-pin").value = ""; $("#l-err").hidden = true; go("home"); }
  catch (err) { $("#l-err").hidden = false; $("#l-err").textContent = err.message; }
};
$("#logout").onclick = async () => { await api("logout", {}); go("login"); };
