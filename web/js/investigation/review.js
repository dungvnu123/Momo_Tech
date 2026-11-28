const REVIEW_LABEL = { confirmed: "Đồng ý với nhận định của phiên này", rejected: "Bác bỏ nhận định của phiên này", needs_information: "Cần kiểm tra thêm" };
const reviewTime = value => new Date(value).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });
let reviewRequest = 0;

async function staffApi(path, body) {
  const response = await fetch("api/" + path, {
    ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
    signal: AbortSignal.timeout(30000),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Không thực hiện được; kiểm tra nội dung và quyền nhân viên");
  return data;
}

function staffLogin() {
  const dialog = $("#staff-login");
  $("#staff-login-error").textContent = "";
  $("#staff-login-form").onsubmit = async (event) => {
    event.preventDefault();
    const button = $("#staff-login-submit");
    button.disabled = true;
    try {
      await staffApi("staff/login", { username: $("#staff-username").value, password: $("#staff-password").value });
      $("#staff-password").value = "";
      dialog.close();
      if (current) await loadVerification(current);
    } catch (error) { $("#staff-login-error").textContent = error.message; }
    finally { button.disabled = false; }
  };
  dialog.showModal();
}

async function loadVerification(alertId, preferredVersion = null) {
  const request = ++reviewRequest, box = $("#verification");
  box.hidden = false;
  box.innerHTML = '<h3>Xác minh của nhân viên</h3><p role="status">Đang tải…</p>';
  const active = () => request === reviewRequest && current === alertId;
  try {
    const { user } = await staffApi("staff/me");
    if (!active()) return;
    if (!user) {
      box.innerHTML = '<h3>Xác minh của nhân viên</h3><p>Agent tự điều tra. Nhân viên đăng nhập để xem lịch sử và xác minh kết quả sau đó.</p><button class="btn ghost" id="staff-signin">Đăng nhập nhân viên</button>';
      $("#staff-signin").onclick = staffLogin;
      return;
    }
    let versions = [];
    const review = await staffApi(`cases/${encodeURIComponent(alertId)}/verification`);
    const page = await staffApi(`cases/${encodeURIComponent(alertId)}/versions`);
    if (!active()) return;
    versions = page.items;
    let nextVersion = page.next_offset;
    box.innerHTML = `<h3>Xác minh của nhân viên</h3><p>${esc(user.display_name)} · ${esc(user.role)} <button id="staff-signout" class="chip">Đăng xuất nhân viên</button></p>
      <p class="muted">Xác minh gắn với đúng phiên bản Agent. Đồng ý với nhận định không đồng nghĩa đã xác nhận tội phạm hoặc thực hiện chặn tiền.</p>
      <label>Phiên bản kết quả <select id="review-version"></select></label>
      <button id="more-versions" class="chip" hidden>Thêm phiên bản</button>
      <div id="review-preview"></div><div id="review-form-container"></div>
      <p id="review-message" role="status"></p><h4>Lịch sử xác minh</h4><div id="review-history"></div>
      <button id="more-reviews" class="chip" hidden>Thêm lịch sử</button>`;
    $("#staff-signout").onclick = async () => {
      try { await staffApi("staff/logout", {}); if (active()) await loadVerification(alertId); }
      catch (error) { if (active()) $("#review-message").textContent = error.message; }
    };
    const options = () => {
      $("#review-version").innerHTML = versions.map(v => `<option value="${esc(v.version_id)}">${esc(reviewTime(v.created_at))} · ${esc(v.mode)} · ${esc(v.verdict)}</option>`).join("");
      $("#more-versions").hidden = nextVersion === null;
    };
    const appendReviews = (items) => {
      $("#review-history").insertAdjacentHTML("beforeend", items.map(r => `<article class="staff-review"><b>${esc(REVIEW_LABEL[r.outcome])}</b>
        <p>${esc(r.reason)}</p><small>${esc(r.display_name)} · ${esc(reviewTime(r.created_at))} · phiên ${esc(r.version_id)} · lần ${r.revision}</small>
        <p class="muted">Nguồn: ${r.evidence_refs.map(esc).join(", ") || "Đang yêu cầu bổ sung"}</p></article>`).join(""));
    };
    options();
    if (versions.some(v => v.version_id === preferredVersion)) $("#review-version").value = preferredVersion;
    appendReviews(review.items);
    if (!review.items.length) $("#review-history").textContent = "Chưa có xác minh của nhân viên.";
    let nextReview = review.next_offset;
    $("#more-reviews").hidden = nextReview === null;
    $("#more-reviews").onclick = async (event) => {
      event.currentTarget.disabled = true;
      try {
        const data = await staffApi(`cases/${encodeURIComponent(alertId)}/verification?offset=${nextReview}`);
        if (!active()) return;
        appendReviews(data.items); nextReview = data.next_offset;
        $("#more-reviews").hidden = nextReview === null;
      } catch (error) { if (active()) $("#review-message").textContent = error.message; }
      finally { if (active()) $("#more-reviews").disabled = false; }
    };
    const selectVersion = async () => {
      const version = $("#review-version").value;
      $("#review-form-container").innerHTML = "";
      if (!version) { $("#review-preview").textContent = "Chưa có kết quả đã lưu. Chạy Điều tra trước."; return; }
      try {
        const data = await staffApi(`cases/${encodeURIComponent(alertId)}/versions/${encodeURIComponent(version)}`);
        if (!active() || $("#review-version").value !== version) return;
        const c = data.case;
        $("#review-preview").innerHTML = `<h4>Nhận định Agent đang được xem</h4><p>${esc(c.summary || c.verdict)}</p>
          <p>${esc(c.cluster_assessment?.reason || c.benign_explanation || "")}</p>
          <ul>${(c.evidence || []).map(e => `<li>${esc(typeof e === "string" ? e : e.claim)}</li>`).join("")}</ul>
          ${renderCaseAssessments(c, esc)}
          ${(c.transaction_assessments || []).map(t => `<article><b>${esc(t.transfer_id)} · ${esc(t.recommendation)}</b><p>${esc(t.reason)}</p>${(t.evidence || []).map(e => renderCaseEvidence(e, c, esc)).join("")}</article>`).join("")}
          ${c.missing_information?.length ? `<p>Thông tin thiếu: ${c.missing_information.map(esc).join("; ")}</p>` : ""}`;
        $("#review-preview").querySelectorAll("[data-assessment-app]").forEach(button => {
          button.onclick = () => openDossier(button.dataset.assessmentApp, c.as_of);
        });
        if (user.role === "viewer" || c.mode !== "gemini" || c.status !== "completed") {
          $("#review-form-container").textContent = user.role === "viewer" ? "Tài khoản chỉ xem." : "Chỉ xác minh kết quả Agent đã hoàn thành; bản mẫu luật/lỗi được giữ để tham khảo.";
          return;
        }
        $("#review-form-container").innerHTML = `<form id="case-review-form">
          <label>Kết quả kiểm tra <select id="review-outcome">${Object.entries(REVIEW_LABEL).map(([k,v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select></label>
          <label>Lý do và căn cứ <textarea id="review-reason" minlength="10" maxlength="1500" required></textarea></label>
          <label>Nguồn đã đối chiếu (giữ Ctrl để chọn nhiều)<select id="review-sources" multiple size="5">${data.source_records.map(ref => `<option value="${esc(ref)}">${esc(ref)}</option>`).join("")}</select></label>
          <label class="review-share"><input id="review-share" type="checkbox"> Chia sẻ lý do với Agent ở lần điều tra sau; tránh nhập dữ liệu cá nhân</label>
          <button id="review-submit" class="btn">Lưu xác minh</button></form>`;
        $("#case-review-form").onsubmit = async (event) => {
          event.preventDefault(); $("#review-submit").disabled = true;
          const payload = { version_id: version, expected_revision: review.revision,
            outcome: $("#review-outcome").value, reason: $("#review-reason").value,
            evidence_refs: [...$("#review-sources").selectedOptions].map(o => o.value), share_with_agent: $("#review-share").checked };
          if (payload.outcome !== "needs_information" && !payload.evidence_refs.length) {
            $("#review-message").textContent = "Chọn ít nhất một nguồn đã đối chiếu để đồng ý hoặc bác bỏ nhận định.";
            $("#review-submit").disabled = false;
            return;
          }
          try {
            await staffApi(`cases/${encodeURIComponent(alertId)}/reviews`, payload);
            if (active()) await loadVerification(alertId, version);
          } catch (error) { if (active()) { $("#review-message").textContent = error.message; $("#review-submit").disabled = false; } }
        };
      } catch (error) { if (active()) $("#review-message").textContent = error.message; }
    };
    $("#review-version").onchange = selectVersion;
    $("#more-versions").onclick = async (event) => {
      event.currentTarget.disabled = true;
      try {
        const selected = $("#review-version").value;
        const data = await staffApi(`cases/${encodeURIComponent(alertId)}/versions?offset=${nextVersion}`);
        if (!active()) return;
        versions.push(...data.items); nextVersion = data.next_offset; options(); $("#review-version").value = selected;
      } catch (error) { if (active()) $("#review-message").textContent = error.message; }
      finally { if (active()) $("#more-versions").disabled = false; }
    };
    await selectVersion();
  } catch (error) {
    if (active()) { box.textContent = error.message; const retry = document.createElement("button"); retry.textContent = "Tải lại xác minh"; retry.onclick = () => loadVerification(alertId); box.append(retry); }
  }
}

$("#staff-login-open").onclick = staffLogin;
$("#staff-login-close").onclick = () => $("#staff-login").close();
