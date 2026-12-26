(function () {
  var STORAGE_KEY = "classmate:scroll-memory";

  function getScroller() {
    return document.querySelector(".main");
  }

  function currentY() {
    var main = getScroller();
    var mainTop = main ? main.scrollTop : 0;
    var winTop =
      window.scrollY ||
      document.documentElement.scrollTop ||
      document.body.scrollTop ||
      0;
    return Math.max(mainTop, winTop);
  }

  function applyY(value) {
    var main = getScroller();
    var mainMax = main ? Math.max(0, main.scrollHeight - main.clientHeight) : 0;
    var winMax = Math.max(
      0,
      (document.documentElement.scrollHeight || 0) - window.innerHeight
    );
    var limit = Math.max(mainMax, winMax);
    var y = Math.min(Math.max(0, value), limit);
    if (main) main.scrollTop = y;
    var html = document.documentElement;
    var previousBehavior = html.style.scrollBehavior;
    html.style.scrollBehavior = "auto";
    window.scrollTo(0, y);
    html.style.scrollBehavior = previousBehavior;
  }

  function remember(force) {
    try {
      sessionStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          path: window.location.pathname,
          y: currentY(),
          force: !!force,
        })
      );
    } catch (error) {
      /* storage unavailable: skip scroll memory */
    }
  }

  function takeSaved() {
    try {
      var raw = sessionStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      sessionStorage.removeItem(STORAGE_KEY);
      var saved = JSON.parse(raw);
      if (!saved || typeof saved.y !== "number") return null;
      return saved;
    } catch (error) {
      return null;
    }
  }

  function restore() {
    var saved = takeSaved();
    if (!saved || saved.y <= 0) return;
    if (window.location.hash) return;
    if (!saved.force && saved.path !== window.location.pathname) return;
    applyY(saved.y);
    window.requestAnimationFrame(function () {
      applyY(saved.y);
      window.requestAnimationFrame(function () {
        applyY(saved.y);
      });
    });
  }

  function samePathUrl(link) {
    var url;
    try {
      url = new URL(link.href, window.location.href);
    } catch (error) {
      return null;
    }
    if (url.origin !== window.location.origin) return null;
    if (url.pathname !== window.location.pathname) return null;
    if (url.hash) return null;
    return url;
  }

  function onClick(event) {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var link = event.target && event.target.closest
      ? event.target.closest("a[href]")
      : null;
    if (!link) return;
    if (link.target && link.target !== "_self") return;
    if (link.hasAttribute("download")) return;
    var url = samePathUrl(link);
    if (!url) return;
    if (url.search === window.location.search) {
      if (link.closest(".pager")) event.preventDefault();
      return;
    }
    remember(false);
  }

  function init() {
    restore();
    document.addEventListener("click", onClick);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  window.ClassMateScrollMemory = { remember: remember };
})();
