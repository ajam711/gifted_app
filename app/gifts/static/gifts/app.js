(function () {
  var THEME_KEY = "gifted-theme";
  var ACCENT_KEY = "gifted-accent";
  var THEME_COLORS = {
    clean: "#F5F6F8",
    warm: "#FAF6F0",
    contrast: "#FFFFFF",
    dark: "#0F1117",
    retro: "#F4ECD8",
    postmark: "#F4ECD8",
    forge: "#1B1916",
  };
  // Web fonts load only for the themes that need them.
  var THEME_FONTS = {
    postmark: "https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500;700&family=IBM+Plex+Sans:wght@400;500;600&display=swap",
    forge: "https://fonts.googleapis.com/css2?family=Grenze+Gotisch:wght@600;700&family=Alegreya+Sans:wght@400;500;700&display=swap",
  };

  function loadThemeFonts(theme) {
    var href = THEME_FONTS[theme];
    if (!href) return;
    var link = document.getElementById("theme-fonts");
    if (link && link.getAttribute("href") === href) return;
    if (!link) {
      link = document.createElement("link");
      link.rel = "stylesheet";
      link.id = "theme-fonts";
      document.head.appendChild(link);
    }
    link.setAttribute("href", href);
  }

  function normalizeTheme(theme) {
    return THEME_COLORS[theme] ? theme : "clean";
  }

  function currentTheme() {
    return normalizeTheme(document.documentElement.getAttribute("data-theme") || "clean");
  }

  function currentAccent() {
    return document.documentElement.getAttribute("data-accent") || "";
  }

  function setMetaTheme(theme) {
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", THEME_COLORS[theme] || THEME_COLORS.clean);
  }

  function applyTheme(theme, accent) {
    theme = normalizeTheme(theme);
    document.documentElement.setAttribute("data-theme", theme);
    if (accent) document.documentElement.setAttribute("data-accent", accent);
    else document.documentElement.removeAttribute("data-accent");
    setMetaTheme(theme);
    loadThemeFonts(theme);
    document.querySelectorAll("[data-theme-option]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.getAttribute("data-theme-option") === theme ? "true" : "false");
    });
    document.querySelectorAll("[data-accent-option]").forEach(function (btn) {
      var value = btn.getAttribute("data-accent-option") || "";
      btn.setAttribute("aria-pressed", value === accent ? "true" : "false");
    });
  }

  function persist(theme, accent) {
    try {
      localStorage.setItem(THEME_KEY, normalizeTheme(theme));
      if (accent) localStorage.setItem(ACCENT_KEY, accent);
      else localStorage.removeItem(ACCENT_KEY);
    } catch (err) {}
  }

  var signedIn = document.documentElement.hasAttribute("data-signed-in");
  if (signedIn) {
    applyTheme(currentTheme(), currentAccent());
  }

  document.addEventListener("click", function (event) {
    if (!signedIn) return;
    var themeBtn = event.target.closest("[data-theme-option]");
    if (themeBtn) {
      var theme = normalizeTheme(themeBtn.getAttribute("data-theme-option"));
      applyTheme(theme, currentAccent());
      persist(theme, currentAccent());
      return;
    }
    var accentBtn = event.target.closest("[data-accent-option]");
    if (accentBtn) {
      var accent = accentBtn.getAttribute("data-accent-option") || "";
      if (accent === currentAccent()) accent = "";
      applyTheme(currentTheme(), accent);
      persist(currentTheme(), accent);
    }
  });

  var sidebar = document.getElementById("sidebar");
  var backdrop = document.getElementById("sidebar-backdrop");
  var openBtn = document.getElementById("menu-button");
  var closeBtn = document.getElementById("sidebar-close");
  var lastFocus = null;

  function focusables() {
    if (!sidebar) return [];
    return Array.prototype.slice.call(
      sidebar.querySelectorAll('a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])')
    );
  }

  function openSidebar() {
    if (!sidebar) return;
    lastFocus = document.activeElement;
    sidebar.classList.add("is-open");
    sidebar.hidden = false;
    sidebar.setAttribute("aria-hidden", "false");
    if (backdrop) backdrop.hidden = false;
    if (openBtn) openBtn.setAttribute("aria-expanded", "true");
    document.body.classList.add("sidebar-open");
    var first = focusables()[0];
    if (first) first.focus();
  }

  function closeSidebar() {
    if (!sidebar) return;
    sidebar.classList.remove("is-open");
    sidebar.setAttribute("aria-hidden", "true");
    if (backdrop) backdrop.hidden = true;
    if (openBtn) openBtn.setAttribute("aria-expanded", "false");
    document.body.classList.remove("sidebar-open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  if (openBtn) openBtn.addEventListener("click", openSidebar);
  if (closeBtn) closeBtn.addEventListener("click", closeSidebar);
  if (backdrop) backdrop.addEventListener("click", closeSidebar);

  document.addEventListener("keydown", function (event) {
    if (!sidebar || !sidebar.classList.contains("is-open")) return;
    if (event.key === "Escape") {
      event.preventDefault();
      closeSidebar();
      return;
    }
    if (event.key !== "Tab") return;
    var nodes = focusables();
    if (!nodes.length) return;
    var first = nodes[0];
    var last = nodes[nodes.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
    });
  }
})();
