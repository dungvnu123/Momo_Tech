const shieldVerdicts = {
  scam: { title: "Lừa đảo", detail: "Đừng chuyển tiền", style: "v-hold" },
  suspicious: { title: "Đáng ngờ", detail: "Cần xác minh thêm", style: "v-warn" },
  safe: { title: "An toàn", detail: "Không thấy dấu hiệu lừa", style: "v-allow" }
};

for (const guide of document.querySelectorAll("details.shield-recovery")) {
  guide.insertAdjacentHTML("beforeend", `<ol>
    <li>Dừng gửi thêm tiền. Báo giao dịch và yêu cầu tra soát qua ứng dụng chính thức của ngân hàng hoặc ví. Nếu không vào được ứng dụng, gọi số hỗ trợ in trên thẻ hoặc đến quầy giao dịch.</li>
    <li>Nếu có giao dịch bạn không thực hiện, yêu cầu tạm khóa thẻ hoặc tài khoản bị ảnh hưởng. Nếu nghi SIM bị chiếm quyền, liên hệ ngay nhà mạng qua kênh chính thức.</li>
    <li>Giữ biên lai, mã giao dịch và tin nhắn gốc để cung cấp cho nơi tiếp nhận.</li>
  </ol>`);
}

function shieldVerdictView(result) {
  let fallbackSource = "";
  if (result.mode === "rules_fallback" || result.mode === "luật (AI lỗi)") {
    fallbackSource = "DeepSeek chưa trả được kết quả phân tích hợp lệ. Lá chắn đang dùng luật dự phòng.";
  } else if (result.mode === "luật (chưa cấu hình AI)" || result.mode === "mock") {
    fallbackSource = "DeepSeek chưa được cấu hình. Lá chắn đang dùng luật dự phòng.";
  }
  const legacyUncertain = !result.assessment_status && fallbackSource && (
    result.verdict === "safe" || (result.verdict === "suspicious" &&
      (result.confidence == null || result.confidence <= 0.5) && !result.graph_memory?.length)
  );
  const inconclusive = result.assessment_status === "inconclusive" || result.verdict === "inconclusive";
  if (inconclusive || legacyUncertain) {
    return {
      title: "Chưa thể kết luận", detail: "", style: "", source: fallbackSource,
      reasons: inconclusive && result.reasons?.length ? result.reasons :
        ["Chưa đủ thông tin để xác định mức độ rủi ro của tin nhắn."],
      advice: (inconclusive && result.advice) || "Hãy đối chiếu với bên liên quan qua kênh chính thức trước khi làm theo yêu cầu."
    };
  }
  const source = fallbackSource || (result.mode === "deepseek" ? "Phân tích bởi DeepSeek." : "");
  return { ...shieldVerdicts[result.verdict], source, reasons: result.reasons, advice: result.advice };
}
