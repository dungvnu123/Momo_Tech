(() => {
  const pane = document.querySelector("#jobs");
  const root = document.querySelector("#ai-usage");
  if (!pane || !root) return;
  const el = id => document.getElementById("ai-usage-" + id);
  const traceLabels = {
    run_id: "Phiên điều tra", event_id: "Sự kiện nền", chat_request_id: "Lượt hội thoại",
    conversation_id: "Cuộc hội thoại", request_id: "Yêu cầu", alert_id: "Cảnh báo"
  };
  const traceFields = Object.keys(traceLabels);
  const count = value => Number.isFinite(value) ? formatCount(value) : "—";
  const date = value => value ? formatDateTime(value) : "—";
  const ms = value => Number.isFinite(value) ? count(Math.round(value)) + " ms" : "Chưa rõ";
  let version = 0;
  let detailVersion = 0;
  let requestController;
  let detailController;
  let groups = [];
  let groupPages = [null];
  let groupPage = 0;
  let nextGroupCursor = null;
  let callPages = [null];
  let callPage = 0;
  let nextCallCursor = null;
  let windowUntil = null;
  let selectedTrace = null;
  let lastFilters = null;
  let knownFeatures = new Set();

  async function read(path, signal) {
    const response = await fetch("api/" + path, {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: AbortSignal.any([signal, AbortSignal.timeout(30000)])
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(typeof data.detail === "string" ? data.detail : "Không tải được số liệu. Vui lòng thử lại.");
      error.status = response.status;
      throw error;
    }
    return data;
  }

  function state(target, message, { error = false, retry = false, auth = false, restart = false } = {}) {
    target.hidden = false;
    target.classList.toggle("is-error", error);
    target.replaceChildren();
    const text = document.createElement("div");
    text.textContent = message;
    target.append(text);
    if (retry || auth) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn ghost";
      button.dataset.usageAction = auth ? "login" : target === el("state") ? "retry" : restart ? "restart-detail" : "retry-detail";
      button.textContent = auth ? "Đăng nhập nhân viên" : "Tải lại số liệu";
      target.append(button);
    }
  }

  function showError(target, error) {
    const auth = error.status === 401 || error.status === 403;
    const message = auth ? "Cần đăng nhập bằng tài khoản nhân viên để xem mức sử dụng AI." :
      error.name === "TimeoutError" ? "Hết thời gian tải số liệu. Bạn có thể tải lại." :
        error.status === 422 ? "Trang dữ liệu đã thay đổi hoặc bộ lọc không hợp lệ. Hãy làm mới số liệu." : error.message;
    state(target, message, { error: true, retry: !auth, auth, restart: error.status === 422 });
  }

  function tokenValue(metric, attempts) {
    if (!metric) return "Chưa rõ";
    const unknown = metric.unknown_attempts || 0;
    if (unknown && attempts <= unknown) return "Chưa rõ";
    return count(metric.known_sum) + (unknown ? "+" : "");
  }

  function renderTokens(summary) {
    const metrics = [
      ["input_tokens", "Token đầu vào"], ["output_tokens", "Token đầu ra"],
      ["cache_hit_tokens", "Input trúng cache"], ["cache_miss_tokens", "Input trượt cache"]
    ];
    el("tokens").innerHTML = metrics.map(([key, label]) => {
      const metric = summary.tokens?.[key];
      const unknown = metric?.unknown_attempts;
      const hint = !metric ? "Nhà cung cấp chưa trả số liệu" : unknown ?
        `${count(unknown)} lượt chưa rõ${summary.http_attempts > unknown ? " · chỉ cộng phần đã biết" : ""}` :
        "Đủ số liệu trong phạm vi đã chọn";
      return `<div class="ai-usage-card"><span>${esc(label)}</span><strong>${esc(tokenValue(metric, summary.http_attempts))}</strong><small>${esc(hint)}</small></div>`;
    }).join("");
    const total = summary.tokens?.total_tokens;
    el("total").textContent = `Token tổng: ${tokenValue(total, summary.http_attempts)}${total?.unknown_attempts ? ` · ${count(total.unknown_attempts)} lượt chưa rõ tổng token` : ""}`;
    const latency = summary.http_duration_ms || {};
    const retryUnknown = summary.attempts_without_retry_metadata || 0;
    el("http").innerHTML = [
      ["Lần gọi HTTP", count(summary.http_attempts), ""],
      ["Lần thử lại", count(summary.retry_http_attempts), retryUnknown ? `${count(retryUnknown)} lượt chưa rõ lần thử` : ""],
      ["Lần gọi lỗi", count(summary.error_attempts), ""],
      ["HTTP p50", ms(latency.p50), ""], ["HTTP p95", ms(latency.p95), latency.unknown_attempts ? `${count(latency.unknown_attempts)} lượt thiếu thời gian` : ""]
    ].map(([label, value, hint]) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}${hint ? `<br><small>${esc(hint)}</small>` : ""}</dd></div>`).join("");
  }

  function renderScope(data) {
    const storage = data.storage || {};
    const notes = [
      `${date(data.window?.from)} → ${date(data.window?.until)} (giờ Việt Nam).`,
      "Chỉ gồm các lần gọi đã được ghi nhận từ khi bật thu thập, trong thời gian và giới hạn lưu trữ; không khôi phục lịch sử cũ.",
      "Dấu + là tổng phần token đã biết; chưa rõ không có nghĩa là 0. p50/p95 đo từng lần gọi HTTP, gồm lần thử lại, không phải thời gian xử lý cả hồ sơ."
    ];
    if (Number.isFinite(storage.retained_records)) notes.push(`Đang lưu ${count(storage.retained_records)} bản ghi${Number.isFinite(storage.max_records) ? ` / tối đa ${count(storage.max_records)}` : ""}.`);
    if (storage.oldest_timestamp) notes.push(`Bản ghi sớm nhất còn lưu: ${date(storage.oldest_timestamp)}.`);
    if (storage.evicted_records > 0) notes.push(`${count(storage.evicted_records)} bản ghi cũ đã ra khỏi giới hạn hiển thị.`);
    if (storage.dropped_records > 0) notes.push(`${count(storage.dropped_records)} bản ghi không lưu được xuống đĩa.`);
    if (storage.persistence_enabled === false) notes.push("Hiện chỉ lưu trong bộ nhớ, dữ liệu sẽ mất khi khởi động lại.");
    const degraded = storage.persistence_degraded === true || storage.persistence_enabled !== false && storage.persistence_available === false;
    if (degraded) notes.push("Lưu trữ đang suy giảm; số liệu có thể thiếu hoặc không còn sau khi khởi động lại.");
    el("scope").textContent = notes.join(" ");
    el("scope").classList.toggle("is-degraded", degraded);
  }

  function renderFeatures(summary) {
    Object.keys(summary.features || {}).forEach(feature => knownFeatures.add(feature));
    const selected = el("feature").value;
    el("feature").innerHTML = '<option value="">Tất cả chức năng</option>' + [...knownFeatures].sort().map(feature => `<option value="${esc(feature)}">${esc(feature)}</option>`).join("");
    el("feature").value = selected;
  }

  function getTrace(group) {
    return Object.entries(group.trace || {}).find(([field, value]) => traceFields.includes(field) && value != null && String(value) !== "");
  }

  function renderGroups(data) {
    groups = Array.isArray(data.by_trace) ? data.by_trace : [];
    el("group-count").textContent = `${count(data.group_count)} nhóm`;
    el("groups").innerHTML = groups.length ? groups.map((group, index) => {
      const trace = getTrace(group);
      const features = Object.keys(group.features || {});
      const inputUnknown = group.tokens?.input_tokens?.unknown_attempts || 0;
      const outputUnknown = group.tokens?.output_tokens?.unknown_attempts || 0;
      return `<tr><td>${esc(trace ? traceLabels[trace[0]] : "Chưa gắn ID")}<code class="ai-usage-id">${esc(trace ? trace[1] : "Không thể truy ngược riêng nhóm này")}</code></td>
        <td>${esc(features.join(", ") || "Chưa rõ")}</td><td>${esc(count(group.http_attempts))}<small>${esc(count(group.retry_http_attempts))} thử lại · ${esc(count(group.error_attempts))} lỗi</small></td>
        <td>${esc(tokenValue(group.tokens?.input_tokens, group.http_attempts))} / ${esc(tokenValue(group.tokens?.output_tokens, group.http_attempts))}${inputUnknown || outputUnknown ? `<small>Chưa rõ: ${esc(count(inputUnknown))} input · ${esc(count(outputUnknown))} output</small>` : ""}</td>
        <td>${esc(date(group.last_timestamp))}</td><td><button class="btn ghost ai-usage-row-action" type="button" data-usage-group="${index}"${trace ? "" : " disabled"}>Xem chi tiết</button></td></tr>`;
    }).join("") : '<tr><td colspan="6" class="ai-usage-empty">Chưa có lần gọi HTTP nào được ghi nhận khớp với bộ lọc.</td></tr>';
    nextGroupCursor = data.next_cursor || null;
    el("page").textContent = `Trang ${groupPage + 1} · ${groups.length} nhóm trên trang`;
    el("prev").disabled = groupPage === 0;
    el("next").disabled = !nextGroupCursor;
  }

  function renderQueue(data) {
    const metrics = [
      ["Đang chờ", data.counts?.pending || 0], ["Đang chạy", data.running_count], ["Chờ thử lại", data.retrying_count],
      ["Thất bại", data.failed_count], ["Lease hết hạn", data.expired_lease_count]
    ];
    const waiting = data.counts?.waiting_for_model;
    if (Number.isFinite(waiting)) metrics.push(["Chờ model", waiting]);
    const oldest = data.oldest_pending_seconds;
    const oldestText = Number.isFinite(oldest) ? oldest < 60 ? `${count(Math.round(oldest))} giây` : `${count(Math.round(oldest / 60))} phút` : "—";
    document.querySelector("#ai-queue-metrics").innerHTML = metrics.map(([label, value]) => `<span${value > 0 && ["Thất bại", "Lease hết hạn"].includes(label) ? ' class="is-warning"' : ""}>${esc(label)}<strong>${esc(count(value))}</strong></span>`).join("") + `<span>Chờ lâu nhất<strong>${esc(oldestText)}</strong></span>`;
  }

  function closeDetail() {
    detailVersion++;
    detailController?.abort();
    selectedTrace = null;
    el("detail").hidden = true;
    el("calls").replaceChildren();
    el("groups").querySelectorAll(".is-selected").forEach(row => row.classList.remove("is-selected"));
  }

  function filters() {
    return { hours: el("hours").value, feature: el("feature").value, group_by: el("group").value, trace_id: el("search").value.trim() };
  }

  function query(values) {
    return new URLSearchParams(Object.entries(values).filter(([, value]) => value !== "" && value != null));
  }

  async function load({ reset = true } = {}) {
    if (!pane.open) return;
    const current = ++version;
    requestController?.abort();
    requestController = new AbortController();
    const controller = requestController;
    closeDetail();
    if (reset) { groupPages = [null]; groupPage = 0; windowUntil = null; lastFilters = filters(); }
    const params = query({ ...lastFilters, limit: "20" });
    if (groupPages[groupPage]) params.set("cursor", groupPages[groupPage]);
    if (windowUntil) params.set("until", windowUntil);
    el("content").hidden = true;
    el("refresh").disabled = true;
    root.setAttribute("aria-busy", "true");
    state(el("state"), "Đang tải số liệu đã ghi nhận…");
    const queue = read("ai/realtime/summary", controller.signal).then(data => {
      if (current === version && pane.open) renderQueue(data);
    }).catch(error => {
      if (current === version && !controller.signal.aborted) document.querySelector("#ai-queue-metrics").textContent = "Chưa tải được chỉ số hàng đợi: " + error.message;
    });
    try {
      const data = await read("ai/observability/usage?" + params, controller.signal);
      if (current !== version || !pane.open) return;
      windowUntil = data.window?.until || null;
      renderTokens(data.summary || {});
      renderScope(data);
      renderFeatures(data.summary || {});
      renderGroups(data);
      el("state").hidden = true;
      el("content").hidden = false;
    } catch (error) {
      if (current !== version || controller.signal.aborted || !pane.open) return;
      showError(el("state"), error);
    } finally {
      if (current === version) { el("refresh").disabled = false; root.removeAttribute("aria-busy"); }
    }
    await queue;
  }

  function callIds(call) {
    return ["record_id", ...traceFields, "response_id"].filter(field => call[field] != null && String(call[field]) !== "").map(field => `<dt>${esc(field)}</dt><dd>${esc(call[field])}</dd>`).join("");
  }

  async function loadCalls() {
    if (!pane.open || !selectedTrace) return;
    const current = ++detailVersion;
    detailController?.abort();
    detailController = new AbortController();
    const controller = detailController;
    const params = query({ ...lastFilters, group_by: selectedTrace[0], trace_id: selectedTrace[1], limit: "20" });
    if (windowUntil) params.set("until", windowUntil);
    if (callPages[callPage]) params.set("cursor", callPages[callPage]);
    el("detail-content").hidden = true;
    el("detail").setAttribute("aria-busy", "true");
    state(el("detail-state"), "Đang tải từng lần gọi HTTP…");
    try {
      const data = await read("ai/observability/calls?" + params, controller.signal);
      if (current !== detailVersion || !pane.open) return;
      const calls = Array.isArray(data.items) ? data.items : [];
      el("calls").innerHTML = calls.length ? calls.map(call => {
        const failed = Boolean(call.error_code) || Number(call.status_code) >= 400;
        const status = call.status_code == null ? "Chưa rõ HTTP" : `HTTP ${call.status_code}`;
        return `<tr><td>${esc(date(call.timestamp))}<small>${esc(call.model || "Chưa rõ model")} · ${esc(call.feature || "Chưa rõ chức năng")}</small></td>
          <td><span class="tag${failed ? " hot" : ""}">${esc(status)}</span>${call.error_code ? `<small>${esc(call.error_code)}</small>` : ""}${call.finish_reason ? `<small>Kết thúc: ${esc(call.finish_reason)}</small>` : ""}</td>
          <td>${esc(ms(call.duration_ms))}</td><td>${esc(call.input_tokens == null ? "Chưa rõ" : count(call.input_tokens))} / ${esc(call.output_tokens == null ? "Chưa rõ" : count(call.output_tokens))}<small>Tổng: ${esc(call.total_tokens == null ? "Chưa rõ" : count(call.total_tokens))}</small></td>
          <td>${esc(call.cache_hit_tokens == null ? "Chưa rõ" : count(call.cache_hit_tokens))} / ${esc(call.cache_miss_tokens == null ? "Chưa rõ" : count(call.cache_miss_tokens))}</td>
          <td>${esc(call.attempt == null ? "Chưa rõ lần thử" : `Lần ${call.attempt}`)}<details><summary>Các ID</summary><dl class="ai-usage-call-ids">${callIds(call)}</dl></details></td></tr>`;
      }).join("") : '<tr><td colspan="6" class="ai-usage-empty">Không còn bản ghi của nhóm này trong phạm vi lưu trữ.</td></tr>';
      nextCallCursor = data.next_cursor || null;
      el("call-page").textContent = `Trang ${callPage + 1} · ${count(data.total_records)} lần gọi HTTP`;
      el("call-prev").disabled = callPage === 0;
      el("call-next").disabled = !nextCallCursor;
      el("detail-state").hidden = true;
      el("detail-content").hidden = false;
    } catch (error) {
      if (current !== detailVersion || controller.signal.aborted || !pane.open) return;
      showError(el("detail-state"), error);
    } finally {
      if (current === detailVersion) el("detail").removeAttribute("aria-busy");
    }
  }

  pane.addEventListener("toggle", () => {
    if (pane.open) load();
    else {
      version++;
      requestController?.abort();
      closeDetail();
      el("refresh").disabled = false;
      root.removeAttribute("aria-busy");
    }
  });
  el("filters").addEventListener("submit", event => { event.preventDefault(); load(); });
  ["hours", "feature", "group"].forEach(id => el(id).addEventListener("change", () => load()));
  el("refresh").addEventListener("click", () => load());
  el("prev").addEventListener("click", () => { if (groupPage > 0) { groupPage--; load({ reset: false }); } });
  el("next").addEventListener("click", () => { if (nextGroupCursor) { groupPages[++groupPage] = nextGroupCursor; load({ reset: false }); } });
  el("groups").addEventListener("click", event => {
    const button = event.target.closest("[data-usage-group]");
    if (!button || button.disabled) return;
    closeDetail();
    selectedTrace = getTrace(groups[Number(button.dataset.usageGroup)]);
    if (!selectedTrace) return;
    button.closest("tr").classList.add("is-selected");
    callPages = [null]; callPage = 0;
    el("detail-id").textContent = `${traceLabels[selectedTrace[0]]}: ${selectedTrace[1]}`;
    el("detail").hidden = false;
    loadCalls();
    el("detail").scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
  el("detail-close").addEventListener("click", closeDetail);
  el("call-prev").addEventListener("click", () => { if (callPage > 0) { callPage--; loadCalls(); } });
  el("call-next").addEventListener("click", () => { if (nextCallCursor) { callPages[++callPage] = nextCallCursor; loadCalls(); } });
  root.addEventListener("click", event => {
    const action = event.target.closest("[data-usage-action]")?.dataset.usageAction;
    if (action === "retry") load();
    if (action === "retry-detail") loadCalls();
    if (action === "restart-detail") { callPages = [null]; callPage = 0; loadCalls(); }
    if (action === "login" && typeof staffLogin === "function") staffLogin(null, { onSuccess: () => load() });
  });

  const identity = document.querySelector("#staff-identity");
  if (identity) {
    let identityKey = typeof staffSessionVersion === "undefined" ? "" : String(staffSessionVersion);
    new MutationObserver(() => {
      const nextKey = typeof staffSessionVersion === "undefined" ? "" : String(staffSessionVersion);
      if (nextKey === identityKey) return;
      identityKey = nextKey;
      version++;
      requestController?.abort();
      closeDetail();
      knownFeatures = new Set();
      el("feature").innerHTML = '<option value="">Tất cả chức năng</option>';
      el("content").hidden = true;
      el("tokens").replaceChildren();
      el("groups").replaceChildren();
      document.querySelector("#ai-queue-metrics").replaceChildren();
      state(el("state"), "Phiên đăng nhập đã thay đổi. Mở hoặc làm mới bảng để xem số liệu.");
      el("refresh").disabled = false;
      if (pane.open) load();
    }).observe(identity, { childList: true, subtree: true, characterData: true });
  }
})();
