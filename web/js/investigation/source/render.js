function renderSourceValue(value, escape, field = "") {
  if (value === null || value === undefined) return '<span class="muted">Chưa có dữ liệu</span>';
  if (typeof value === "string" && (field.endsWith("amount") || field.endsWith("_vnd")) && /^\d+(\.\d+)?$/.test(value))
    return renderSourceValue(Number(value), escape, field);
  if (Array.isArray(value)) return value.length
    ? `<ol class="source-records">${value.map(row => `<li>${renderSourceValue(row, escape, field)}</li>`).join("")}</ol>`
    : '<span class="muted">Không có bản ghi trong kết quả này</span>';
  if (typeof value === "object") return Object.keys(value).length
    ? `<dl class="source-fields">${Object.entries(value).map(([key, item]) => `<div><dt>${escape(sourceLabel(key))}</dt><dd>${renderSourceValue(item, escape, key)}</dd></div>`).join("")}</dl>`
    : '<span class="muted">Chưa có thông tin chi tiết</span>';
  if (typeof value === "boolean") return value ? "Có" : "Không";
  if (typeof value === "number") {
    if (field.endsWith("amount") || field.endsWith("_vnd")) return escape(value.toLocaleString("vi-VN") + " ₫");
    if (field.endsWith("ratio")) return escape((value * 100).toLocaleString("vi-VN", { maximumFractionDigits: 2 }) + "%");
    return escape(value.toLocaleString("vi-VN"));
  }
  if ((field.endsWith("_at") || field === "as_of" || field === "ts") && /^\d{4}-\d{2}-\d{2}T/.test(value)) {
    const date = new Date(value);
    if (!Number.isNaN(date.getTime())) return escape(date.toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" }));
  }
  const translated = ["status", "decision", "recommendation", "outcome", "result", "annotation_mode", "alert_kind", "type", "recipient_type", "verification_status", "code"].includes(field)
    && Object.hasOwn(SOURCE_VALUES, value) ? SOURCE_VALUES[value] : null;
  return escape(translated || value);
}

function renderToolResult(result, escape) {
  let value = result;
  if (typeof value === "string") {
    try { value = JSON.parse(value); }
    catch { return `<p class="muted">${escape(value)}</p>`; }
  }
  const failed = value && typeof value === "object" && value.ok === false;
  const payload = value && typeof value === "object" && "ok" in value ? (failed ? value.error : value.data) : value;
  return `<details class="tool-data"><summary>${failed ? "Chưa truy xuất được dữ liệu · xem lý do" : "Xem thông tin đã truy xuất"}</summary>
    <div class="source-content">${renderSourceValue(payload, escape)}</div></details>`;
}
