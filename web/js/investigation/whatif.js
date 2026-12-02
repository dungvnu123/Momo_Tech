// Phân tích trên bản sao; phiên AI được theo dõi riêng, không ghi đè kết luận gốc.
const WHATIF_LINK = { ip: "ip", device: "dev", reference: "ref", recipient: "rcv", sim: "sim" };
const WHATIF_DECISION = { investigate: "Đủ căn cứ điều tra", skip: "Chưa đủ căn cứ — cần xác minh thêm" };
const WHATIF_ROLE = {
  suspected_participant: "Nghi liên quan phối hợp", possible_victim: "Có dấu hiệu bị hại",
  no_adverse_evidence: "Chưa thấy bằng chứng bất lợi", undetermined: "Chưa xác định vai trò"
};
let whatIfRequestId = 0, whatIfSelection = null, whatIfES = null;

function whatIfReset() {
  whatIfRequestId++;
  whatIfES?.close();
  whatIfES = null;
  whatIfSelection = null;
  cy?.elements().removeClass("whatif-off");
  document.querySelectorAll("#whatif .wf-chip").forEach((b) => b.classList.remove("sel"));
  $("#whatif-result").innerHTML = "";
}

function whatIfIsCurrent(selection) {
  return whatIfSelection === selection && current === selection.alertId &&
    alertSelectionVersion === selection.selectionVersion && whatIfRequestId === selection.requestId;
}

async function loadWhatIf(id, alert) {
  const box = $("#whatif");
  box.hidden = true;
  whatIfReset();
  const requestId = whatIfRequestId, selectionVersion = alertSelectionVersion;
  if ((alert.kind || "cluster") !== "cluster") return;
  let r;
  try { r = await api(`alerts/${id}/robustness`); } catch { return; }
  if (current !== id || requestId !== whatIfRequestId || selectionVersion !== alertSelectionVersion || !r.families.length) return;
  const fragile = r.label === "fragile";
  $("#whatif-label").className = `wf-label ${fragile ? "fragile" : "solid"}`;
  $("#whatif-label").textContent = fragile ? "Mong manh" : "Vững";
  $("#whatif-sub").textContent = (fragile
    ? (r.critical.length ? "Bỏ một nhóm dấu hiệu then chốt sẽ làm cảnh báo chưa đủ căn cứ theo luật — cần xác minh thêm."
      : "Các dấu hiệu hiện có chưa đủ để đánh giá độ vững của cảnh báo — cần xác minh thêm.")
    : "Luật vẫn đề nghị điều tra khi bỏ riêng từng nhóm dấu hiệu; các bằng chứng vẫn cần đối chiếu.")
    + (r.n_reports ? ` Ngoài ra có ${r.n_reports} tin báo liên quan — tin báo cũng cần đối chiếu.` : "");
  $("#whatif-chips").innerHTML = r.families.map((f) =>
    `<button class="chip wf-chip${r.critical.includes(f.family) ? " crit" : ""}" data-family="${esc(f.family)}"
       title="${r.critical.includes(f.family) ? "Dấu hiệu then chốt: bỏ đi là hết căn cứ" : ""}">${esc(f.label)}</button>`).join("");
  box.hidden = false;
}

function renderWhatIfSnapshot(r) {
  const kept = r.after.decision === "investigate";
  const sig = (xs) => xs.length ? xs.map((k) => `<span class="tag">${esc(SIG[k] || k)}</span>`).join("") : '<span class="muted">không còn</span>';
  const groups = r.groups_after.map((g) => `<li>${g.app_ids.map(esc).join(", ")} <small>— nối bằng ${g.links.map(esc).join(", ")}</small></li>`).join("");
  return `<p class="wf-note">Bản thử khi bỏ “${esc(r.label)}” — dữ liệu và kết luận gốc giữ nguyên.</p>
    <div class="wf-compare">
      <div><b>Trước</b><span class="wf-dec ${r.before.decision}">${esc(WHATIF_DECISION[r.before.decision] || r.before.decision)}</span>${sig(r.before.signals)}</div>
      <div><b>Sau khi bỏ</b><span class="wf-dec ${r.after.decision}">${esc(WHATIF_DECISION[r.after.decision] || r.after.decision)}</span>${sig(r.after.signals)}</div>
    </div>
    ${r.n_reports ? `<p>Vẫn còn <b>${esc(r.n_reports)} tin báo</b> liên quan cần đối chiếu.</p>` : ""}
    <p><b>Có thể chỉ là:</b> ${esc(r.benign)}</p>
    ${groups ? `<p><b>Hồ sơ còn liên kết sau khi bỏ dấu hiệu${kept ? "" : " <small>(liên kết chưa tới ngưỡng cảnh báo)</small>"}:</b></p><ul>${groups}</ul>` : ""}
    ${r.detached.length ? `<p><b>Cần đánh giá lại</b> (chỉ nối vào cụm nhờ dấu hiệu vừa bỏ): ${r.detached.map(esc).join(", ")}</p>` : ""}
    <p><b>${kept ? "Nên kiểm tra thêm" : "Cần xác minh trước khi xử lý"}:</b></p><ul>${r.questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>`;
}

async function runWhatIf(family) {
  whatIfReset();
  const selection = whatIfSelection = { alertId: current, family, requestId: whatIfRequestId, selectionVersion: alertSelectionVersion };
  document.querySelectorAll("#whatif .wf-chip").forEach((b) => b.classList.toggle("sel", b.dataset.family === family));
  $("#whatif-result").innerHTML = '<p class="muted">Đang phân tích thử…</p>';
  let r;
  try { r = await api(`alerts/${selection.alertId}/what-if?drop=${encodeURIComponent(family)}`); }
  catch (e) {
    if (whatIfIsCurrent(selection)) $("#whatif-result").innerHTML = `<p class="err">${esc(e.message)}</p>`;
    return;
  }
  if (!whatIfIsCurrent(selection)) return;
  selection.snapshot = r;
  $("#whatif-result").innerHTML = renderWhatIfSnapshot(r) + (family === "ip" ? `
    <div class="wf-ai-actions"><button class="btn" data-whatif-ai>Nhờ AI đánh giá lại khi bỏ IP</button>
      <small>Đối chiếu bằng chứng còn lại và vai trò từng hồ sơ trong một bản thử riêng.</small></div>
    <section class="wf-ai-result" id="whatif-ai-result" hidden aria-label="Kết quả đánh giá lại khi bỏ IP"></section>` : "");
  if (cy) {
    cy.elements().removeClass("whatif-off");
    const link = WHATIF_LINK[family];
    if (link) cy.nodes(`[kind='${link}']`).forEach((n) => n.addClass("whatif-off").connectedEdges().addClass("whatif-off"));
    r.detached.forEach((x) => cy.$id(x).addClass("whatif-off"));
  }
}

function renderWhatIfAIResult(result) {
  const evidence = (rows) => (rows || []).map((row) => renderCaseEvidence(row, result, esc)).join("");
  const comparisons = result.application_comparisons || [];
  return `<div class="wf-ai-heading"><h4>Đánh giá lại khi bỏ IP</h4><span class="tag">${result.mode === "deepseek" ? "AI · DeepSeek" : "Theo luật"}</span></div>
    <p class="wf-note">Chỉ là bản thử để đối chiếu. Kết luận và xác minh của hồ sơ gốc giữ nguyên.</p>
    ${result.base_version_id ? `<p class="muted">Đối chiếu kết luận gốc: ${esc(result.base_version_id)}</p>` : '<p class="muted">Chưa có kết luận gốc để đối chiếu vai trò.</p>'}
    <p>${esc(result.summary)}</p>
    <h5>Bằng chứng không phụ thuộc IP</h5>
    ${result.independent_evidence?.length ? evidence(result.independent_evidence) : '<p class="muted">Bản thử chưa dẫn được bản ghi độc lập để xác minh. Cần đối chiếu thêm trước khi kết luận.</p>'}
    ${comparisons.length ? `<h5>Vai trò từng hồ sơ trước và sau</h5><div class="wf-app-comparisons">${comparisons.map((row) => `<article>
      <b>${esc(row.app_id)}</b><div class="wf-role-compare"><span><small>Trước</small>${esc(WHATIF_ROLE[row.before_role] || row.before_role)}</span>
      <span><small>Sau khi bỏ IP</small>${esc(WHATIF_ROLE[row.after_role] || row.after_role)}</span></div>
      <p>${esc(row.reason)}</p>${evidence(row.evidence)}</article>`).join("")}</div>` : ""}
    ${result.missing_information?.length ? `<h5>Cần xác minh thêm</h5><ul>${result.missing_information.map((text) => `<li>${esc(text)}</li>`).join("")}</ul>` : ""}`;
}

function whatIfAIMessage(selection, text, error = false) {
  if (!whatIfIsCurrent(selection)) return;
  const box = $("#whatif-ai-result");
  box.hidden = false;
  box.innerHTML = `<p class="${error ? "err" : "muted"}">${esc(text)}</p>`;
}

async function runWhatIfAI() {
  const selection = whatIfSelection;
  if (!selection || selection.family !== "ip" || !selection.snapshot || selection.running || !whatIfIsCurrent(selection)) return;
  selection.running = true;
  $("[data-whatif-ai]").disabled = true;
  whatIfAIMessage(selection, "Đang tạo phiên đánh giá lại khi bỏ IP…");
  try {
    const run = await api(`alerts/${selection.alertId}/what-if-runs`, { drop: "ip" });
    if (!whatIfIsCurrent(selection)) return;
    selection.runId = run.run_id;
    followWhatIfRun(selection, run);
  } catch (error) {
    if (!whatIfIsCurrent(selection)) return;
    selection.running = false;
    $("[data-whatif-ai]").disabled = false;
    whatIfAIMessage(selection, `Chưa bắt đầu được bản thử: ${error.message}`, true);
  }
}

function followWhatIfRun(selection, run) {
  whatIfES?.close();
  const es = whatIfES = new EventSource(run.events_url || `api/investigation-runs/${run.run_id}/events`);
  const stale = () => !whatIfIsCurrent(selection) || selection.runId !== run.run_id || whatIfES !== es;
  let receivedResult = false;
  whatIfAIMessage(selection, "Đang đối chiếu bằng chứng còn lại sau khi bỏ IP…");
  const showResult = (result) => {
    if (stale() || !result) return;
    receivedResult = true;
    $("#whatif-ai-result").innerHTML = renderWhatIfAIResult(result);
  };
  es.onmessage = (message) => {
    if (stale()) { es.close(); return; }
    let event;
    try { event = JSON.parse(message.data); } catch { return; }
    if (event.type === "case") showResult(event.case);
    else if (event.type === "result") showResult(event.result);
    else if (event.type === "step" && !receivedResult) whatIfAIMessage(selection, event.thought || "Đang đối chiếu bằng chứng…");
  };
  es.addEventListener("end", async (message) => {
    es.close();
    if (stale()) return;
    let end;
    try { end = JSON.parse(message.data); } catch { end = { status: "failed" }; }
    let resultReadError = null;
    if (end.status === "completed" && !receivedResult) {
      try {
        const stored = await api(`investigation-runs/${run.run_id}`);
        if (stale()) return;
        showResult(stored.result);
      } catch (error) {
        if (stale()) return;
        resultReadError = error.message;
      }
    }
    if (stale()) return;
    if (end.status !== "completed") whatIfAIMessage(selection,
      `Bản thử chưa hoàn thành${end.error_code ? ` (${end.error_code})` : ""}. Có thể thử lại; kết luận gốc được giữ nguyên.`, true);
    else if (!receivedResult) whatIfAIMessage(selection,
      `Chưa đọc được kết quả bản thử${resultReadError ? `: ${resultReadError}` : ". Có thể thử lại"}. Kết luận gốc được giữ nguyên.`, true);
    whatIfES = null;
    selection.running = false;
    $("[data-whatif-ai]").disabled = false;
  });
  es.onerror = () => {
    if (stale()) { es.close(); return; }
    if (!receivedResult) whatIfAIMessage(selection, "Mất kết nối — đang nối lại. Bản thử vẫn chạy trên máy chủ…");
  };
}

$("#whatif-chips").onclick = (e) => {
  const b = e.target.closest(".wf-chip");
  if (!b) return;
  if (b.classList.contains("sel")) whatIfReset();
  else runWhatIf(b.dataset.family);
};
$("#whatif-result").addEventListener("click", (e) => {
  if (e.target.closest("[data-whatif-ai]")) runWhatIfAI();
});
