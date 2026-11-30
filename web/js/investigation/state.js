const SIG = {
  ref_hub: "tham chiếu chung",
  ip_block: "dải IP VPN",
  home_ip_burst: "cùng IP nhà riêng",
  sim_block: "lô SIM mới",
  emulator: "giả lập",
  ekyc: "eKYC bất thường",
  fast_out_stranger: "chuyển nhanh khác tên",
  shared_recipient: "nơi nhận chung",
  device_hub: "thiết bị chung",
  simo: "Cờ SIMO",
  fpd_cluster: "Cùng quá hạn kỳ đầu"
};
const SEV = {
  khan: "Khẩn",
  cao: "Cao",
  tb: "Trung bình"
};
const VERD = {
  fraud_ring: ["Nghi liên quan", "hot"],
  victims: ["Có dấu hiệu bị hại", ""],
  benign: ["Chưa thấy bất thường", ""]
};
const F = {
  day: "",
  sev: new Set(),
  kind: "",
  verdict: "",
  min_conf: 0,
  latest: true,
  q: "",
  sort: "priority",
  h0: 0,
  h1: 24
};
const fmtTs = (ts) => formatDateTime(ts, true);
let cy, current, liveES;
let alertSelectionVersion = 0;
let alertInteractionVersion = 0;
