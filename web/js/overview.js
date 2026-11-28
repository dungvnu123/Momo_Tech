let overviewRequest = null;

function readOverview() {
  return overviewRequest ||= api("overview").catch(error => {
    overviewRequest = null;
    throw error;
  });
}

function renderSystemStatus(data) {
  const mode = $("#mode");
  mode.textContent = data.ai_mode === "gemini" ? "Gemini · đã cấu hình" : "AI · theo luật";
  mode.title = (data.ai?.last_success_at ? "Lần chạy thành công gần nhất: " + formatDateTime(data.ai.last_success_at) : "Chưa ghi nhận lượt gọi AI thành công.") +
    (data.cached_cases_mode === "mock" ? " Kết quả dựng sẵn là dữ liệu mô phỏng." : "");
}

function heroNet() {
  const g = $(".hero-net g");
  let h = "";
  const pts = Array.from({
    length: 18
  }, (_, i) => [20 + (i % 6) * 32 + (i % 2) * 8, 20 + Math.floor(i / 6) * 45 + (i % 3) * 6]);
  pts.forEach((a, i) => pts.slice(i + 1).forEach((b) => {
    if (Math.hypot(a[0] - b[0], a[1] - b[1]) < 52) h += `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="white" stroke-opacity=".45"/>`;
  }));
  pts.forEach((p, i) => (h += `<circle cx="${p[0]}" cy="${p[1]}" r="${[3, 8, 12].includes(i) ? 6 : 3.5}" fill="${[3, 8, 12].includes(i) ? "#ffd1e8" : "white"}"/>`));
  g.innerHTML = h;
}
async function overview() {
  heroNet();
  const [o, m] = await Promise.all([readOverview(), api("metrics")]);
  renderSystemStatus(o);
  // Số liệu dưới đây tính trên DỮ LIỆU MÔ PHỎNG lịch sử; hoạt động mới + kết quả AI thực xem ở "Công việc AI" (tab Lưới & Thám tử)
  const steps = [
    [o.events, "Sự kiện đã xử lý"],
    [o.candidates, "Hồ sơ có tín hiệu"],
    [o.clusters, "Cụm có quan hệ"],
    [o.alerts, "Cảnh báo đã sinh", true],
    [m.cases?.fraud_flagged, "Hồ sơ nghi liên quan · chưa xác minh", true]
  ];
  const icons = ["database", "file", "network", "shield", "user"];
  $("#funnel").innerHTML = steps.map(([n, t, ai], index) => `<div class="step ${ai ? "ai" : ""}"><div class="step-index">BƯỚC 0${index + 1}<svg class="icon" aria-hidden="true"><use href="assets/icons.svg#${icons[index]}"/></svg></div><b>${num(n)}</b><span>${t}</span></div>`).join("");
  if (!m.fraud) return;
  $("#compare").innerHTML = `
    <div class="stat bad"><h3>Luật cố định<small>Kết hợp 5 quy tắc sàng lọc</small></h3><div class="big">${num(m.rules_baseline.n)}</div>hồ sơ bị gắn cờ<br>Gắn nhầm <b>${num(m.rules_baseline.victims_as_fraud)} / ${num(m.victims)}</b> hồ sơ có nhãn nạn nhân.</div>
    <div class="stat"><h3>Sàng lọc quan hệ<small>Lớp ứng viên của Thiên La</small></h3><div class="big">${num(m.candidate.fraud)}<span class="stat-denominator"> / ${num(m.fraud)}</span></div>hồ sơ có nhãn gian lận vào tập ứng viên<br>Bao phủ <b>${num(m.candidate.victims)} / ${num(m.victims)}</b> hồ sơ có nhãn nạn nhân.</div>
    <div class="stat good" id="stat-last"><h3>Nhận định đã lưu<small>Chưa được nhân viên xác minh</small></h3><div class="big">${num(m.cases.fraud_flagged)}</div>hồ sơ được đánh giá nghi liên quan<br>Khớp nhãn <b>${num(m.cases.fraud_hit)} / ${num(m.fraud)}</b>; nhầm ${num(m.cases.benign_as_fraud)} hồ sơ vô hại, ${num(m.cases.victims_as_fraud)} nạn nhân.</div>`;
  const dur = (h) => h == null ? "Chưa phát hiện" : h < 1 ? `${num(Math.round(h * 60))} phút` : h < 48 ? `${num(h)} giờ` : `${num(Math.round(h / 24))} ngày`;
  $("#ttd").innerHTML = `<table class="ttd"><thead><tr><th scope="col">Nhóm đánh giá</th><th scope="col">Hồ sơ đầu tiên</th><th scope="col">Cảnh báo đầu tiên</th><th scope="col">Thời gian phát hiện</th></tr></thead><tbody>
    ${m.time_to_alert.map((r) => `<tr><td>${esc(r.group)} · ${esc(r.name)}</td><td>${formatDateTime(r.first_seen)}</td><td>${formatDateTime(r.first_alert)}</td>
      <td class="speed ${r.hours != null && r.hours <= 3 ? "fast" : "slow"}">${dur(r.hours)}</td></tr>`).join("")}</tbody></table>`;
}
