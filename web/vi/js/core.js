const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;"
} [c]));
const vnd = formatMoney;
const digits = (s) => String(s).replace(/\D/g, "");
const fmtTs = (ts) => formatDateTime(ts, true);
// Khoá chống gửi lặp: cùng nội dung → cùng key cho tới khi server trả lời (mất mạng rồi bấm lại vẫn chỉ ghi 1 lần)
const IDEM = new Map();
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now() + "-" + Math.random().toString(36).slice(2));

function idemKey(op, body) {
  const k = op + JSON.stringify(body);
  if (!IDEM.has(k)) IDEM.set(k, newKey());
  return [k, IDEM.get(k)];
}
// POST tài chính: gắn Idempotency-Key, khoá nút trong lúc chờ; server đã trả lời (thành công/lỗi) thì bỏ key
async function payApi(op, body, btn) {
  const [k, key] = idemKey(op, body);
  if (btn) btn.disabled = true;
  try {
    const d = await api(op, body, key);
    IDEM.delete(k);
    return d;
  } catch (err) {
    if (!err.network) IDEM.delete(k);
    throw err;
  } finally {
    if (btn) btn.disabled = false;
  }
}
async function api(path, body, key) {
  const headers = {
    "Content-Type": "application/json",
    ...(key ? {
      "Idempotency-Key": key
    } : {})
  };
  let r;
  try {
    r = await fetch("../api/khach/" + path, body !== undefined ? {
      method: "POST",
      headers,
      body: JSON.stringify(body)
    } : {});
  } catch {
    const e = new Error("Mất kết nối — bấm lại để gửi tiếp (không bị trừ tiền hai lần)");
    e.network = true;
    throw e;
  }
  if (r.status === 401 && path !== "login") {
    go("login");
    throw new Error("Phiên đã hết, đăng nhập lại");
  }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Dữ liệu không hợp lệ");
  return d;
}

function go(screen) {
  if (screen === "login" && typeof resetChat === "function") resetChat();
  document.querySelectorAll(".screen").forEach((s) => s.classList.toggle("on", s.id === "s-" + screen));
  ({
    home,
    inbox,
    history,
    loan: loanScreen,
    chat: chatScreen
  })[screen]?.();
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-go]");
  if (b) go(b.dataset.go);
});
