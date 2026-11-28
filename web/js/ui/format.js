const VI_TIME_ZONE = "Asia/Ho_Chi_Minh";

function formatCount(value) {
  if (value === null || value === undefined || value === "" || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat("vi-VN", {
    maximumFractionDigits: 2
  }).format(Number(value));
}

function formatMoney(value) {
  return formatCount(value) === "—" ? "—" : new Intl.NumberFormat("vi-VN", {
    style: "currency",
    currency: "VND",
    maximumFractionDigits: 0,
  }).format(Number(value));
}

function parseVietnamTime(value) {
  if (!value) return null;
  let input = String(value).replace(" ", "T");
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(input)) input += "+07:00";
  const date = value instanceof Date ? value : new Date(input);
  return Number.isNaN(date.getTime()) ? null : date;
}

function formatDateTime(value, compact = false) {
  const date = parseVietnamTime(value);
  if (!date) return "—";
  const time = new Intl.DateTimeFormat("vi-VN", {
    timeZone: VI_TIME_ZONE,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23"
  }).format(date);
  const day = new Intl.DateTimeFormat("vi-VN", {
    timeZone: VI_TIME_ZONE,
    day: "2-digit",
    month: "2-digit",
    ...(compact ? {} : {
      year: "numeric"
    })
  }).format(date);
  return `${time} · ${day}`;
}
