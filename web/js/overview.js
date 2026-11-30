let overviewRequest = null;

function readOverview() {
  return overviewRequest ||= api("overview").catch(error => {
    overviewRequest = null;
    throw error;
  });
}

function renderSystemStatus(data) {
  const mode = $("#mode");
  mode.textContent = data.ai?.configured ? "DeepSeek · đã cấu hình" : "AI · theo luật";
  mode.title = (data.ai?.last_success_at ? "Lần chạy thành công gần nhất: " + formatDateTime(data.ai.last_success_at) : "Chưa ghi nhận lượt gọi AI thành công.") +
    (data.cached_cases_mode === "mock" ? " Kết quả dựng sẵn là dữ liệu mô phỏng." : "");
}

async function overview() {
  const [o, m] = await Promise.all([readOverview(), api("metrics")]);
  renderSystemStatus(o);
  $("#overview-ai-status").textContent = o.ai?.configured ? "DeepSeek đã cấu hình · kết quả cần được xác minh" : "Đang dùng luật · chưa cấu hình model";
  const worker = o.ai?.worker || {};
  $("#overview-worker-counts").innerHTML = [
    [(worker.pending || 0) + (worker.retry || 0), "Đang chờ"],
    [worker.running || 0, "Đang chạy"],
    [worker.completed || 0, "Hoàn thành"],
    [(worker.failed || 0) + (worker.waiting_for_model || 0), "Cần kiểm tra"]
  ].map(([count, label]) => `<div><b>${num(count)}</b><span>${label}</span></div>`).join("");
  const steps = [
    [o.events, "Sự kiện đã xử lý"],
    [o.candidates, "Hồ sơ có tín hiệu"],
    [o.clusters, "Cụm có quan hệ"],
    [o.alerts, "Cảnh báo đã sinh", true],
    [m.cases?.fraud_flagged, "Hồ sơ nghi liên quan · chưa xác minh", true]
  ];
  const icons = ["database", "file", "network", "shield", "user"];
  $("#funnel").innerHTML = steps.map(([n, t, ai], index) => `<div class="step ${ai ? "ai" : ""}"><div class="step-index">BƯỚC 0${index + 1}<svg class="icon" aria-hidden="true"><use href="assets/icons.svg#${icons[index]}"/></svg></div><b>${num(n)}</b><span>${t}</span></div>`).join("");
  if (!m.rules_baseline || !m.candidate || !m.cases) {
    $("#compare").innerHTML = '<p class="note">Chưa có số liệu đánh giá cho tập dữ liệu này.</p>';
    $("#ttd").textContent = "Chưa có mốc thời gian để đối chiếu.";
    $("#fast-detection-list").textContent = "Chưa có nhóm được phát hiện.";
    return;
  }
  $("#compare").innerHTML = `
    <div class="stat bad"><h3>Luật cố định<small>Kết hợp 5 quy tắc sàng lọc</small></h3><div class="big">${num(m.rules_baseline.n)}</div>hồ sơ bị gắn cờ<br>Gắn nhầm <b>${num(m.rules_baseline.victims_as_fraud)} / ${num(m.victims)}</b> hồ sơ có nhãn nạn nhân.</div>
    <div class="stat"><h3>Sàng lọc quan hệ<small>Lớp ứng viên của Thiên La</small></h3><div class="big">${num(m.candidate.fraud)}<span class="stat-denominator"> / ${num(m.fraud)}</span></div>hồ sơ có nhãn gian lận vào tập ứng viên<br>Bao phủ <b>${num(m.candidate.victims)} / ${num(m.victims)}</b> hồ sơ có nhãn nạn nhân.</div>
    <div class="stat assessment-stat" id="stat-last"><h3>Nhận định đã lưu<small>Chưa được nhân viên xác minh</small></h3><div class="big">${num(m.cases.fraud_flagged)}</div>hồ sơ được đánh giá nghi liên quan<br>Khớp nhãn <b>${num(m.cases.fraud_hit)} / ${num(m.fraud)}</b>; nhầm ${num(m.cases.benign_as_fraud)} hồ sơ vô hại, ${num(m.cases.victims_as_fraud)} nạn nhân.</div>`;
  const dur = (h) => h == null ? "Chưa phát hiện" : h < 1 ? `${num(Math.round(h * 60))} phút` : h < 48 ? `${num(h)} giờ` : `${num(Math.round(h / 24))} ngày`;
  // Phòng ngừa: lúc cảnh báo ĐẦU TIÊN, bao nhiêu hồ sơ của nhóm CHƯA giải ngân → tiền còn giữ lại được
  const pv = m.prevention || {}, fp = m.false_positive || {};
  $("#ttd").innerHTML = `<p class="prevention"><b>Chặn kịp ${num(pv.apps || 0)} hồ sơ · ${vnd(pv.amount || 0)}</b> chưa giải ngân lúc cảnh báo đầu tiên
      ${fp.benign_total ? ` · báo nhầm ${num(fp.flagged)}/${num(fp.benign_total)} hồ sơ vô hại (${(fp.rate * 100).toFixed(3)}%, cận trên 95%: ${(fp.upper95 * 100).toFixed(3)}%)` : ""}</p>
    <table class="ttd"><thead><tr><th scope="col">Nhóm đánh giá</th><th scope="col">Hồ sơ đầu tiên</th><th scope="col">Cảnh báo đầu tiên</th><th scope="col">Thời gian phát hiện</th><th scope="col">Chặn kịp</th></tr></thead><tbody>
    ${(m.time_to_alert || []).map((r) => `<tr><td><b>${esc(r.group)}</b><small>${esc(r.name)}</small></td><td>${formatDateTime(r.first_seen)}</td><td>${formatDateTime(r.first_alert)}</td>
      <td class="speed ${r.hours != null && r.hours <= 3 ? "fast" : "slow"}">${dur(r.hours)}</td>
      <td>${r.total_apps ? `${r.preventable_apps}/${r.total_apps} hồ sơ<small>${vnd(r.preventable_amount)}</small>` : "—"}</td></tr>`).join("")}</tbody></table>`;
  const fastest = (m.time_to_alert || []).filter(row => Number.isFinite(row.hours) && row.hours >= 0).sort((a, b) => a.hours - b.hours).slice(0, 4);
  $("#fast-detection-list").innerHTML = fastest.map((row, index) => `<div class="fast-detection"><span class="rank">0${index + 1}</span><div><b>${esc(row.group)}</b><small>${esc(row.name)}</small></div><span class="detection-duration">${dur(row.hours)}</span></div>`).join("") || '<p class="note">Chưa có nhóm được phát hiện.</p>';
}

$("#overview-refresh").onclick = async event => {
  const button = event.currentTarget;
  button.disabled = true;
  button.querySelector("span").textContent = "Đang tải…";
  $("#overview-status-error").hidden = true;
  overviewRequest = null;
  try {
    await overview();
  } catch (error) {
    $("#overview-status-error").textContent = "Chưa làm mới được số liệu: " + error.message;
    $("#overview-status-error").hidden = false;
  } finally {
    button.disabled = false;
    button.querySelector("span").textContent = "Làm mới";
  }
};
$("[data-open-jobs]").onclick = async () => {
  if (!await show("net")) return;
  $("#jobs").open = true;
  $("#jobs").scrollIntoView({
    block: "start",
    behavior: "smooth"
  });
};
