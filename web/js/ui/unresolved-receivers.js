function unresolvedReceiversHtml(receivers) {
  if (!Array.isArray(receivers) || !receivers.length) return "";
  const items = receivers.map(({ raw, kind }) => {
    const status = kind === "bank_account" ? "Chưa rõ ngân hàng" :
      kind === "wallet" ? "Cần xác minh ví nhận tiền" : "Chưa xác định nơi nhận tiền";
    return `<li><b>${esc(raw)}</b> · ${status}</li>`;
  }).join("");
  const question = receivers.every(r => r.kind === "bank_account")
    ? "Trên biên lai, ngân hàng nhận tiền là ngân hàng nào?"
    : "Biên lai ghi tên ngân hàng hoặc ví nhận tiền nào?";
  return `<section><h3>Số nhận tiền cần xác minh</h3><ul class="reasons">${items}</ul><p>${question}</p></section>`;
}
