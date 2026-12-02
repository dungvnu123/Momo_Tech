const shieldVerdicts = {
  scam: { title: "Lừa đảo", detail: "Đừng chuyển tiền", style: "v-hold" },
  suspicious: { title: "Đáng ngờ", detail: "Cần xác minh thêm", style: "v-warn" },
  safe: { title: "An toàn", detail: "Không thấy dấu hiệu lừa", style: "v-allow" }
};

function shieldVerdictView(result) {
  let source = "";
  if (result.mode === "rules_fallback" || result.mode === "luật (AI lỗi)") {
    source = "AI tạm không phản hồi. Kết quả được đánh giá bằng luật dự phòng.";
  } else if (result.mode === "luật (chưa cấu hình AI)" || result.mode === "mock") {
    source = "Kết quả được đánh giá bằng luật.";
  }
  if (source && result.verdict === "safe" && (result.confidence == null || result.confidence < 0.5)) {
    return { title: "Chưa thấy dấu hiệu rõ", detail: "", style: "", source };
  }
  return { ...shieldVerdicts[result.verdict], source };
}
