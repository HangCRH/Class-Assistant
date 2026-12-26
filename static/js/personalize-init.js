(function () {
  var SITE_TITLE_KEY = "classmate-site-title";
  var PAGE_SIZE_KEY = "classmate-page-size";
  var PAGE_SIZE_COOKIE = "classmate_page_size";
  var DEFAULT_PAGE_SIZE = 10;
  var PAGE_SIZE_MIN = 1;
  var PAGE_SIZE_MAX = 100;
  var baseTitle = document.title;

  function readStorage(key) {
    try {
      return localStorage.getItem(key) || "";
    } catch (e) {
      return "";
    }
  }

  function writeStorage(key, value) {
    try {
      if (value) localStorage.setItem(key, value);
      else localStorage.removeItem(key);
    } catch (e) {}
  }

  function normalizePageSize(value, fallback) {
    var defaultSize = fallback || DEFAULT_PAGE_SIZE;
    var size = parseInt(value, 10);
    if (!isFinite(size) || size < PAGE_SIZE_MIN || size > PAGE_SIZE_MAX) {
      return defaultSize;
    }
    return size;
  }

  function defaultSiteTitle() {
    return document.documentElement.getAttribute("data-site-title") || "";
  }

  function getSiteTitle() {
    return readStorage(SITE_TITLE_KEY).trim();
  }

  function getPageSize() {
    return normalizePageSize(readStorage(PAGE_SIZE_KEY), DEFAULT_PAGE_SIZE);
  }

  function applySiteTitle() {
    var custom = getSiteTitle();
    var siteTitle = defaultSiteTitle();
    if (!custom) {
      document.title = baseTitle;
      return;
    }
    if (siteTitle && baseTitle.indexOf(siteTitle) !== -1) {
      document.title = baseTitle.split(siteTitle).join(custom);
    } else {
      document.title = custom + " " + baseTitle;
    }
  }

  function syncPageSizeCookie() {
    try {
      document.cookie =
        PAGE_SIZE_COOKIE +
        "=" +
        getPageSize() +
        "; path=/; max-age=31536000; SameSite=Lax";
    } catch (e) {}
  }

  applySiteTitle();
  syncPageSizeCookie();

  window.ClassMatePersonalize = {
    DEFAULT_PAGE_SIZE: DEFAULT_PAGE_SIZE,
    PAGE_SIZE_MIN: PAGE_SIZE_MIN,
    PAGE_SIZE_MAX: PAGE_SIZE_MAX,
    defaultSiteTitle: defaultSiteTitle,
    getSiteTitle: getSiteTitle,
    setSiteTitle: function (value) {
      writeStorage(SITE_TITLE_KEY, (value || "").trim());
      applySiteTitle();
    },
    resetSiteTitle: function () {
      writeStorage(SITE_TITLE_KEY, "");
      applySiteTitle();
    },
    getPageSize: getPageSize,
    setPageSize: function (value) {
      var size = normalizePageSize(value, DEFAULT_PAGE_SIZE);
      writeStorage(PAGE_SIZE_KEY, String(size));
      syncPageSizeCookie();
      return size;
    },
    resetPageSize: function () {
      writeStorage(PAGE_SIZE_KEY, "");
      syncPageSizeCookie();
      return DEFAULT_PAGE_SIZE;
    },
  };
})();
