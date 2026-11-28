const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;"
} [c]));
const vnd = formatMoney;
const num = formatCount;
// Lỗi API chuẩn hoá: thông báo dễ hiểu theo mã + mã request để tra log server (err.status, err.requestId)
const API_ERR = {
  403: "Không đủ quyền",
  409: "Dữ liệu vừa thay đổi hoặc yêu cầu bị trùng — tải lại rồi thử",
  422: "Dữ liệu gửi lên không hợp lệ",
  429: "Thao tác quá nhanh — đợi một chút rồi thử lại",
  503: "Hệ thống/AI chưa sẵn sàng"
};
const api = async (path, body, retried, timeoutMs = 30000, method = "POST") => {
  let r;
  try {
    r = await fetch("api/" + path, {
      ...(body ? {
        method,
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify(body)
      } : {}),
      signal: AbortSignal.timeout(timeoutMs)
    });
  } catch (e) {
    throw Object.assign(new Error(e.name === "TimeoutError" ? "Máy chủ phản hồi quá lâu — thử lại" : "Mất kết nối tới máy chủ"), {
      network: true
    });
  }
  if (r.status === 401 && !retried && path !== "login") {
    await askLogin();
    return api(path, body, true, timeoutMs, method);
  }
  if (!r.ok) {
    const d = await r.json().catch(() => ({})),
      id = r.headers.get("X-Request-ID") || d.request_id || "";
    const msg = typeof d.detail === "string" && r.status < 500 ? d.detail : API_ERR[r.status] || (r.status >= 500 ? "Lỗi máy chủ" : r.statusText);
    throw Object.assign(new Error(msg + (id ? ` (mã ${id.slice(0, 8)})` : "")), {
      status: r.status,
      requestId: id
    });
  }
  return r.json();
};
