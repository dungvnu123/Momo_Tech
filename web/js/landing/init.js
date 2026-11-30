(function () {
  try {
    var root = document.documentElement;
    var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (sessionStorage.getItem("thienla-veil") && !reduced) {
      root.classList.add("veiled");
    }
    if (sessionStorage.getItem("thienla-intro") || sessionStorage.getItem("thienla-veil")) {
      root.classList.add("no-intro");
    }
  } catch (err) {
    /* sessionStorage unavailable */
  }

  document.addEventListener("click", function (event) {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    ) {
      return;
    }
    var anchor = event.target.closest ? event.target.closest("a[href]") : null;
    if (!anchor) return;
    if (anchor.target && anchor.target !== "_self") return;
    if (anchor.hasAttribute("download")) return;
    var href = anchor.getAttribute("href");
    if (!href || href.indexOf("#") === 0) return;
    var url;
    try {
      url = new URL(href, window.location.href);
    } catch (err) {
      return;
    }
    if (url.origin !== window.location.origin) return;
    if (url.pathname === window.location.pathname && url.hash) return;
    try {
      sessionStorage.setItem("thienla-veil", "1");
    } catch (err) {
      /* ignore */
    }
  });
})();
