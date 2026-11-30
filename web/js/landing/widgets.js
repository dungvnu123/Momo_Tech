(function () {
  var reduced = function () {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  };

  /* Interactive CSP-safe replacement for .tui-frame[data-threeui] widgets */
  document.querySelectorAll(".tui-frame[data-threeui]").forEach(function (frame) {
    var kind = frame.dataset.threeui;
    var label = String(frame.dataset.text || "Mở Bàn điều hành").slice(0, 32);
    frame.innerHTML = "";

    if (kind === "liquid-metal-button") {
      var wrap = document.createElement("div");
      wrap.className = "tl-widget tl-widget--metal";
      var btn = document.createElement("a");
      btn.className = "tl-metal-pill";
      btn.href = "./";
      btn.textContent = label;
      btn.addEventListener("pointermove", function (ev) {
        var rect = btn.getBoundingClientRect();
        if (!rect.width) return;
        var px = ((ev.clientX - rect.left) / rect.width) * 100;
        var py = ((ev.clientY - rect.top) / rect.height) * 100;
        btn.style.setProperty("--mx", px.toFixed(1) + "%");
        btn.style.setProperty("--my", py.toFixed(1) + "%");
      });
      var cap = document.createElement("span");
      cap.className = "tl-widget__cap";
      cap.textContent = "Đường dẫn nhanh tới bảng điều phối rủi ro";
      wrap.appendChild(btn);
      wrap.appendChild(cap);
      frame.appendChild(wrap);
      return;
    }

    if (kind === "uplink-loader") {
      var box = document.createElement("div");
      box.className = "tl-widget tl-widget--uplink";
      var ring = document.createElement("div");
      ring.className = "tl-uplink-ring";
      ring.innerHTML =
        '<svg viewBox="0 0 120 120" aria-hidden="true">' +
        '<circle cx="60" cy="60" r="46" class="tl-uplink-track"></circle>' +
        '<circle cx="60" cy="60" r="46" class="tl-uplink-arc"></circle>' +
        '<circle cx="60" cy="60" r="26" class="tl-uplink-inner"></circle>' +
        '<circle cx="60" cy="60" r="5" class="tl-uplink-core"></circle>' +
        "</svg>";
      var status = document.createElement("div");
      status.className = "tl-uplink-meta";
      status.innerHTML =
        "<b>FINVAY · LIVE</b><span>Cảnh báo realtime trước giải ngân</span>";
      box.appendChild(ring);
      box.appendChild(status);
      frame.appendChild(box);
    }
  });

  /* Spring-physics toggle switch (.modern-toggle) */
  document.querySelectorAll(".modern-toggle").forEach(function (toggle) {
    var sw = toggle.querySelector(".modern-toggle__switch");
    var thumb = toggle.querySelector(".modern-toggle__thumb");
    var caption = toggle.querySelector(".modern-toggle__caption b");
    if (!sw || !thumb) return;

    var on = toggle.dataset.state !== "off";
    var raf = 0;

    var apply = function (progress, velocity) {
      var travel = Math.max(0, sw.clientWidth - 2 * thumb.offsetLeft - thumb.offsetWidth);
      var stretch = Math.min(1, Math.abs(velocity) / 6);
      var sx = 1 + 0.16 * stretch;
      var sy = 1 - 0.1 * stretch;
      thumb.style.transformOrigin = velocity >= 0 ? "right center" : "left center";
      thumb.style.transform =
        "translate3d(" +
        (progress * travel).toFixed(2) +
        "px, 0, 0) scale(" +
        sx.toFixed(4) +
        ", " +
        sy.toFixed(4) +
        ")";
    };

    sw.addEventListener("click", function () {
      on = !on;
      toggle.dataset.state = on ? "on" : "off";
      sw.setAttribute("aria-checked", String(on));
      if (caption) {
        caption.textContent = on ? (toggle.dataset.onText || "Bật") : (toggle.dataset.offText || "Tắt");
      }
      cancelAnimationFrame(raf);
      var target = on ? 1 : 0;
      var pos = Number(thumb.dataset.progress !== undefined ? thumb.dataset.progress : on ? 1 : 0);
      var vel = Number(thumb.dataset.velocity || 0);
      var last = performance.now();

      if (reduced()) {
        thumb.dataset.progress = String(target);
        thumb.dataset.velocity = "0";
        apply(target, 0);
        return;
      }

      var tick = function (now) {
        var dt = Math.min(0.032, (now - last) / 1000);
        last = now;
        vel += (210 * (target - pos) - 19.5 * vel) * dt;
        pos += vel * dt;
        thumb.dataset.progress = String(pos);
        thumb.dataset.velocity = String(vel);
        apply(pos, vel);
        if (Math.abs(target - pos) < 6e-4 && Math.abs(vel) < 0.006) {
          thumb.dataset.progress = String(target);
          thumb.dataset.velocity = "0";
          apply(target, 0);
          return;
        }
        raf = requestAnimationFrame(tick);
      };
      raf = requestAnimationFrame(tick);
    });

    if (typeof ResizeObserver === "function") {
      new ResizeObserver(function () {
        apply(Number(thumb.dataset.progress !== undefined ? thumb.dataset.progress : on ? 1 : 0), 0);
      }).observe(sw);
    }
    thumb.dataset.progress = on ? "1" : "0";
    apply(on ? 1 : 0, 0);
  });
})();
