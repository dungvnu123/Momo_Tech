// path: web/js/investigation/whatif.js
// Kiểm tra giả thuyết: chọn 1 dấu hiệu → phân tích thử trên bản sao khi bỏ dấu hiệu đó. Dữ liệu và kết luận gốc không đổi.
const WHATIF_LINK = { ip: "ip", device: "dev", reference: "ref", recipient: "rcv", sim: "sim" };
const WHATIF_DECISION = { investigate: "Đủ căn cứ điều tra", skip: "Chưa đủ căn cứ — cần xác minh thêm" };

function whatIfReset() {
  cy?.elements().removeClass("whatif-off");
  document.querySelectorAll("#whatif .wf-chip").forEach((b) => b.classList.remove("sel"));
  $("#whatif-result").innerHTML = "";
}

async function loadWhatIf(id, alert) {
  const box = $("#whatif");
  box.hidden = true;
  whatIfReset();
  if ((alert.kind || "cluster") !== "cluster") return;
  let r;
  try { r = await api(`alerts/${id}/robustness`); } catch { return; }
  if (current !== id || !r.families.length) return;
  const fragile = r.label === "fragile";
  $("#whatif-label").className = `wf-label ${fragile ? "fragile" : "solid"}`;
  $("#whatif-label").textContent = fragile ? "Mong manh" : "Vững";
  $("#whatif-sub").textContent = (fragile
    ? "Các dấu hiệu phụ thuộc vào một nhóm duy nhất — xác minh thêm trước khi xử lý khách."
    : "Bỏ riêng dấu hiệu nào vẫn còn đủ căn cứ điều tra.")
    + (r.n_reports ? ` Ngoài ra có ${r.n_reports} tin báo liên quan — tin báo cũng cần đối chiếu.` : "");
  $("#whatif-chips").innerHTML = r.families.map((f) =>
    `<button class="chip wf-chip${r.critical.includes(f.family) ? " crit" : ""}" data-family="${esc(f.family)}"
       title="${r.critical.includes(f.family) ? "Dấu hiệu then chốt: bỏ đi là hết căn cứ" : ""}">${esc(f.label)}</button>`).join("");
  box.hidden = false;
}

async function runWhatIf(family) {
  const id = current;
  document.querySelectorAll("#whatif .wf-chip").forEach((b) => b.classList.toggle("sel", b.dataset.family === family));
  $("#whatif-result").innerHTML = '<p class="muted">Đang phân tích thử…</p>';
  let r;
  try { r = await api(`alerts/${id}/what-if?drop=${encodeURIComponent(family)}`); }
  catch (e) { $("#whatif-result").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  if (current !== id) return;
  const kept = r.after.decision === "investigate";
  const sig = (xs) => xs.length ? xs.map((k) => `<span class="tag">${esc(SIG[k] || k)}</span>`).join("") : '<span class="muted">không còn</span>';
  const groups = r.groups_after.map((g) => `<li>${g.app_ids.map(esc).join(", ")} <small>— nối bằng ${g.links.map(esc).join(", ")}</small></li>`).join("");
  $("#whatif-result").innerHTML = `
    <p class="wf-note">Bản thử khi bỏ “${esc(r.label)}” — dữ liệu và kết luận gốc giữ nguyên.</p>
    <div class="wf-compare">
      <div><b>Trước</b><span class="wf-dec ${r.before.decision}">${WHATIF_DECISION[r.before.decision]}</span>${sig(r.before.signals)}</div>
      <div><b>Sau khi bỏ</b><span class="wf-dec ${r.after.decision}">${WHATIF_DECISION[r.after.decision]}</span>${sig(r.after.signals)}</div>
    </div>
    ${r.n_reports ? `<p>Vẫn còn <b>${r.n_reports} tin báo</b> liên quan — tin báo không phải trùng hợp nên giữ cảnh báo.</p>` : ""}
    <p><b>Có thể chỉ là:</b> ${esc(r.benign)}</p>
    ${groups ? `<p><b>Hồ sơ vẫn dính nhau nhờ bằng chứng độc lập${kept ? "" : " <small>(liên kết chưa tới ngưỡng cảnh báo)</small>"}:</b></p><ul>${groups}</ul>` : ""}
    ${r.detached.length ? `<p><b>Cần đánh giá lại</b> (chỉ dính vào cụm nhờ dấu hiệu vừa bỏ): ${r.detached.map(esc).join(", ")}</p>` : ""}
    <p><b>${kept ? "Nên kiểm tra thêm" : "Cần xác minh trước khi xử lý"}:</b></p><ul>${r.questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>`;
  if (cy) {   // làm mờ dấu vết đã bỏ + hồ sơ bị tách khỏi cụm
    cy.elements().removeClass("whatif-off");
    const link = WHATIF_LINK[family];
    if (link) cy.nodes(`[kind='${link}']`).forEach((n) => n.addClass("whatif-off").connectedEdges().addClass("whatif-off"));
    r.detached.forEach((x) => cy.$id(x).addClass("whatif-off"));
  }
}

$("#whatif-chips").onclick = (e) => {
  const b = e.target.closest(".wf-chip");
  if (!b) return;
  if (b.classList.contains("sel")) whatIfReset();   // bấm lại = bỏ thử
  else runWhatIf(b.dataset.family);
};
