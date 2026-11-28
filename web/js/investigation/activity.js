// Màn "Công việc AI": hàng việc outbox của worker (sàng lọc/điều tra sự kiện mới) — trạng thái, số lần thử, lỗi, thử lại.
const JOB_ST = { pending: "chờ", retry: "chờ thử lại", running: "đang chạy", completed: "xong", failed: "lỗi", waiting_for_model: "chờ model" };
let jobsBefore = 0;
async function loadJobs(more) {
  const box = $("#jobs-list");
  if (!more) jobsBefore = 0;
  try {
    const p = new URLSearchParams({ limit: 20 });
    if ($("#jobs-status").value) p.set("status", $("#jobs-status").value);
    if (more && jobsBefore) p.set("before", jobsBefore);
    const [rows, sum] = await Promise.all([api("ai/realtime/events?" + p), more ? null : api("ai/realtime/summary")]);
    if (sum) {
      const c = sum.counts, age = sum.oldest_pending_seconds;
      $("#jobs-sub").textContent = Object.keys(JOB_ST).filter((k) => c[k]).map((k) => `${JOB_ST[k]} ${c[k]}`).join(" · ")
        + (age ? ` · việc chờ lâu nhất ${Math.round(age / 60)} phút` : "") || "Chưa có việc nào";
    }
    const html = rows.map((e) => `<li class="job-${e.status}"><b>${esc(e.kind)}</b> ${esc(e.source_id)} · hồ sơ ${esc(e.app_id)}
      <span class="tag">${JOB_ST[e.status] || esc(e.status)}</span> <small class="muted">lần thử ${e.attempts}${e.error_code ? " · lỗi " + esc(e.error_code) : ""} · ${esc((e.created_at || "").slice(11, 19))}</small>
      ${["failed", "waiting_for_model"].includes(e.status) ? `<button class="btn ghost" data-retry="${esc(e.event_id)}">Thử lại</button>` : ""}</li>`).join("");
    box.innerHTML = (more ? box.innerHTML : "") + (html || (more ? "" : `<li class="muted">Không có việc khớp bộ lọc.</li>`));
    if (rows.length) jobsBefore = rows[rows.length - 1].sequence;
    $("#jobs-more").hidden = rows.length < 20;
  } catch (err) {
    box.innerHTML = `<li class="load-error">Không tải được hàng việc AI: ${esc(err.message)}</li>`;   // không nuốt lỗi
  }
}
$("#jobs").addEventListener("toggle", () => { if ($("#jobs").open) loadJobs(); });
$("#jobs-status").onchange = () => loadJobs();
$("#jobs-more").onclick = () => loadJobs(true);
$("#jobs-list").onclick = async (e) => {
  const b = e.target.closest("[data-retry]");
  if (!b) return;
  b.disabled = true;
  try { await api(`ai/realtime/events/${b.dataset.retry}/retry`, {}); loadJobs(); }
  catch (err) { b.disabled = false; alert(err.message); }
};
