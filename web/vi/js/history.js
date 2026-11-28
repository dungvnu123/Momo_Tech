let histBefore = 0;
async function history(more) {
  const rows = await api("transfers?limit=30" + (more && histBefore ? "&before=" + histBefore : ""));
  const ST = { done: ["xong", "ok"], held: ["tạm giữ", "bad"] };
  const html = rows.map((t) => `<div class="msg"><b><span>${esc(t.to_name)} <span class="tag ${ST[t.status][1]}">${ST[t.status][0]}</span></span><small>${fmtTs(t.ts)}</small></b>
      <p>${vnd(t.amount)} · ${esc(t.to_bank)} ${esc(t.to_id)}${t.note ? " · " + esc(t.note) : ""}</p></div>`).join("");
  $("#history").querySelector(".more")?.remove();
  if (more === true) $("#history").insertAdjacentHTML("beforeend", html);
  else $("#history").innerHTML = html || '<p class="muted">Chưa có giao dịch.</p>';
  if (rows.length) histBefore = rows[rows.length - 1].tx_id;
  if (rows.length === 30) {
    $("#history").insertAdjacentHTML("beforeend", '<button class="btn ghost more">Xem thêm</button>');
    $("#history .more").onclick = () => history(true);
  }
}
