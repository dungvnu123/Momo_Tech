// Điều tra theo PHIÊN (run): bấm "Điều tra" tạo run chạy nền trên server; màn này chỉ theo dõi.
// Mất mạng → EventSource tự nối lại (Last-Event-ID) và chỉ nhận phần còn thiếu; tải lại trang → mở lại run đang chạy.
let runES = null,
  runId = null;
const RUN_ST = {
  running: "đang chạy",
  completed: "xong",
  failed: "chưa hoàn thành",
  interrupted: "bị ngắt"
};

function stopInvestigate() {
  runES?.close();
  runES = null;
  runId = null;
  $("#run-state").textContent = "";
}
async function runInvestigate(id) {
  if (!id) return;
  stopInvestigate();
  selectCasePanel("log");
  $("#investigate").disabled = true;
  $("#log").innerHTML = "";
  try {
    const r = await api(`alerts/${id}/investigation-runs`, {});
    if (current === id) followRun(id, r.run_id);
  } catch (err) {
    if (current !== id) return;
    $("#investigate").disabled = false;
    $("#run-state").textContent = "Không bắt đầu được: " + err.message;
  }
}

function followRun(id, rid) {
  runES?.close();
  runId = rid;
  $("#investigate").disabled = true;
  $("#run-state").textContent = "Đang điều tra…";
  const es = runES = new EventSource(`api/investigation-runs/${rid}/events`);
  const stale = () => current !== id || runId !== rid; // đã chuyển cảnh báo/phiên khác → bỏ, không ghi đè màn mới
  es.onmessage = (m) => {
    if (stale()) {
      es.close();
      return;
    }
    const ev = JSON.parse(m.data);
    if (ev.type === "step") {
      $("#log").insertAdjacentHTML("beforeend", `<li><b>${ev.tool ? esc(toolLabel(ev.tool)) : "Bước điều tra"}</b><p>${esc(ev.thought)}</p>${ev.result ? renderToolResult(ev.result, esc) : ""}</li>`);
      cy?.nodes("[kind='app']").addClass("hl");
    } else if (ev.type === "case") {
      showCase(ev.case);
      selectCasePanel("assessment");
      loadVerification(id, ev.case.version_id || null);   // khung xác minh chọn sẵn đúng phiên bản của phiên điều tra này
      loadStaffWorkspace();
    }
  };
  es.addEventListener("end", (m) => {
    es.close();
    if (stale()) return;
    const d = JSON.parse(m.data);
    runES = null;
    $("#investigate").disabled = false;
    $("#run-state").textContent = d.status === "completed" ? "" : `Phiên điều tra ${RUN_ST[d.status] || d.status}${d.error_code ? " (" + d.error_code + ")" : ""} — kết luận cũ (nếu có) được giữ nguyên.`;
    loadRuns(id);
    loadWorkflow(id);
  });
  es.onerror = () => {
    if (!stale() && runES === es) $("#run-state").textContent = "Mất kết nối — đang nối lại, phiên vẫn chạy trên máy chủ…";
  };
}
async function loadRuns(id) {
  const rs = await api(`alerts/${id}/investigation-runs`).catch(() => []);
  if (current !== id) return;
  $("#runs").innerHTML = rs.length ? "Các lần điều tra: " + rs.map((r) =>
    `<button class="chip" data-run="${r.run_id}" title="${r.version_id ? "Có phiên bản kết quả để xác minh" : ""}">${fmtTs(r.created_at.replace(" ", "T"))} · ${RUN_ST[r.status] || r.status}${r.version_id ? " ✓" : ""}</button>`).join("") : "";
  const running = rs.find((r) => r.status === "running");
  if (running && runId !== running.run_id) {
    $("#log").innerHTML = "";
    followRun(id, running.run_id);
  } // tải lại trang giữa chừng
}
$("#runs").onclick = async (e) => { // xem lại kết quả 1 lần điều tra cũ
  const b = e.target.closest("[data-run]");
  if (!b) return;
  const id = current,
    r = await api("investigation-runs/" + b.dataset.run);
  if (current !== id) return;
  if (r.status === "running") {
    $("#log").innerHTML = "";
    selectCasePanel("log");
    followRun(id, r.run_id);
  } else if (r.result) {
    showCase(r.result);
    selectCasePanel("assessment");
    loadVerification(id, r.version_id || null);   // xem lại lần cũ → xác minh đúng phiên bản của lần đó
  } else $("#run-state").textContent = `Phiên này ${RUN_ST[r.status] || r.status}${r.error_code ? " (" + r.error_code + ")" : ""}, không có kết luận.`;
};
