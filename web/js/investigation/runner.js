let runES = null;   // stream điều tra đang mở — chỉ 1, gắn với đúng cảnh báo đã bấm
function stopInvestigate() { runES?.close(); runES = null; }
function runInvestigate(id) {
  stopInvestigate();
  $("#investigate").disabled = true; $("#log").innerHTML = "";
  const es = runES = new EventSource(`api/alerts/${id}/investigate`);
  es.onmessage = (m) => {
    if (current !== id) { es.close(); return; }   // đã chuyển cảnh báo khác → bỏ, không ghi đè màn mới
    const ev = JSON.parse(m.data);
    if (ev.type === "step") {
      $("#log").insertAdjacentHTML("beforeend", `<li><b>${ev.tool ? "Tool · " + esc(ev.tool) : "Giả thuyết"}</b><p>${esc(ev.thought)}</p>${ev.result ? `<p class="muted">→ ${esc(ev.result)}</p>` : ""}</li>`);
      cy?.nodes("[kind='app']").addClass("hl");
    } else if (ev.type === "case") { es.close(); showCase(ev.case); $("#investigate").disabled = false; loadVerification(id); loadStaffWorkspace(); }
  };
  es.onerror = () => { es.close(); if (current === id) $("#investigate").disabled = false; };
}
