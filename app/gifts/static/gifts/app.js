(function () {
  var THEME_KEY = "gifted-theme";
  var ACCENT_KEY = "gifted-accent";
  var COLOR_KEY = "gifted-color";
  // Used when nothing is stored, or the stored theme no longer exists.
  var DEFAULT_THEME = "postmark";
  var THEME_COLORS = {
    swallowtail: "#F7EEDB",
    keepsake: "#F2EFE9",
    dark: "#0B0C10",
    retro: "#F4ECD8",
    postmark: "#F4ECD8",
    forge: "#1B1916",
    christmas: "#0D2A21",
  };
  // Swallowtail's own color choice. The other themes use the accent instead.
  var DEFAULT_COLOR = "cream";
  var SWALLOWTAIL_COLORS = {
    cream: "#F7EEDB",
    sky: "#BFDCF3",
    teal: "#0F4450",
  };
  // Themes whose fonts come from Google. The app serves the others itself.
  var THEME_FONTS = {
    dark: "https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400..700&family=Instrument+Sans:wght@400..700&display=swap",
    forge: "https://fonts.googleapis.com/css2?family=Grenze+Gotisch:wght@600;700&family=Alegreya+Sans:wght@400;500;700&display=swap",
    christmas: "https://fonts.googleapis.com/css2?family=Cabin:wght@400..700&family=Yeseva+One&display=swap",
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

  function readCookie(name) {
    try {
      var match = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
      return match ? decodeURIComponent(match[1]) : "";
    } catch (err) {
      return "";
    }
  }

  function writeCookie(name, value) {
    try {
      document.cookie = name + "=" + encodeURIComponent(value) + "; path=/; max-age=31536000; SameSite=Lax";
    } catch (err) {}
  }

  function clearCookie(name) {
    try {
      document.cookie = name + "=; path=/; max-age=0; SameSite=Lax";
    } catch (err) {}
  }

  function readStoredTheme() {
    var stored = "";
    try { stored = localStorage.getItem(THEME_KEY) || ""; } catch (err) {}
    if (!stored) stored = readCookie(THEME_KEY);
    return stored;
  }

  function normalizeTheme(theme) {
    return THEME_COLORS[theme] ? theme : DEFAULT_THEME;
  }

  function currentTheme() {
    return normalizeTheme(document.documentElement.getAttribute("data-theme"));
  }

  function currentAccent() {
    return document.documentElement.getAttribute("data-accent") || "";
  }

  function normalizeColor(color) {
    return SWALLOWTAIL_COLORS[color] ? color : DEFAULT_COLOR;
  }

  function currentColor() {
    return normalizeColor(document.documentElement.getAttribute("data-color"));
  }

  function setMetaTheme(theme) {
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "swallowtail" ? SWALLOWTAIL_COLORS[currentColor()] : THEME_COLORS[theme]);
  }

  var appIcons = {};
  var appIconData = document.getElementById("app-icons");
  if (appIconData) {
    try { appIcons = JSON.parse(appIconData.textContent) || {}; } catch (err) {}
  }

  // Tab and home screen icons. The mark beside the title is in _brand_mark.html.
  function setAppIcons() {
    var theme = currentTheme();
    var icons = appIcons[theme === "swallowtail" ? theme + "-" + currentColor() : theme];
    if (!icons) return;
    [["icon", icons.favicon], ["apple-touch-icon", icons.touch]].forEach(function (pair) {
      var link = document.querySelector('link[rel="' + pair[0] + '"]');
      if (link && link.getAttribute("href") !== pair[1]) link.setAttribute("href", pair[1]);
    });
  }

  function applyTheme(theme, accent) {
    theme = normalizeTheme(theme);
    document.documentElement.setAttribute("data-theme", theme);
    if (accent) document.documentElement.setAttribute("data-accent", accent);
    else document.documentElement.removeAttribute("data-accent");
    setMetaTheme(theme);
    setAppIcons();
    loadThemeFonts(theme);
    document.querySelectorAll("[data-theme-option]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.getAttribute("data-theme-option") === theme ? "true" : "false");
    });
    document.querySelectorAll("[data-accent-option]").forEach(function (btn) {
      var value = btn.getAttribute("data-accent-option") || "";
      btn.setAttribute("aria-pressed", value === accent ? "true" : "false");
    });
  }

  function applyColor(color) {
    color = normalizeColor(color);
    document.documentElement.setAttribute("data-color", color);
    setMetaTheme(currentTheme());
    setAppIcons();
    document.querySelectorAll("[data-color-option]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.getAttribute("data-color-option") === color ? "true" : "false");
    });
  }

  function persistColor(color) {
    color = normalizeColor(color);
    try { localStorage.setItem(COLOR_KEY, color); } catch (err) {}
    writeCookie(COLOR_KEY, color);
  }

  function persist(theme, accent) {
    theme = normalizeTheme(theme);
    try {
      localStorage.setItem(THEME_KEY, theme);
      if (accent) localStorage.setItem(ACCENT_KEY, accent);
      else localStorage.removeItem(ACCENT_KEY);
    } catch (err) {}
    writeCookie(THEME_KEY, theme);
    if (accent) writeCookie(ACCENT_KEY, accent);
    else clearCookie(ACCENT_KEY);
  }

  var signedIn = document.documentElement.hasAttribute("data-signed-in");
  if (signedIn) {
    var storedTheme = readStoredTheme();
    var theme = normalizeTheme(storedTheme || currentTheme());
    var accent = currentAccent();
    try { accent = localStorage.getItem(ACCENT_KEY) || accent; } catch (err) {}
    var storedColor = "";
    try { storedColor = localStorage.getItem(COLOR_KEY) || ""; } catch (err) {}
    applyTheme(theme, accent);
    applyColor(storedColor || readCookie(COLOR_KEY));
    // Save again on every visit: the server reads the cookie to pick the icons,
    // and some browsers drop cookies set by a script after a week.
    if (storedTheme) persist(theme, accent);
    if (storedColor) persistColor(storedColor);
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
    var colorBtn = event.target.closest("[data-color-option]");
    if (colorBtn) {
      applyColor(colorBtn.getAttribute("data-color-option"));
      persistColor(colorBtn.getAttribute("data-color-option"));
      persist(currentTheme(), currentAccent());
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
  var hideSidebarTimer = null;

  function focusables() {
    if (!sidebar) return [];
    return Array.prototype.slice.call(
      sidebar.querySelectorAll('a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])')
    );
  }

  function finishCloseSidebar() {
    if (!sidebar || sidebar.classList.contains("is-open")) return;
    sidebar.hidden = true;
    if (hideSidebarTimer) {
      clearTimeout(hideSidebarTimer);
      hideSidebarTimer = null;
    }
  }

  function openSidebar() {
    if (!sidebar) return;
    if (hideSidebarTimer) {
      clearTimeout(hideSidebarTimer);
      hideSidebarTimer = null;
    }
    lastFocus = document.activeElement;
    sidebar.hidden = false;
    sidebar.inert = false;
    sidebar.setAttribute("aria-hidden", "false");
    void sidebar.offsetWidth;
    sidebar.classList.add("is-open");
    if (backdrop) backdrop.hidden = false;
    if (openBtn) openBtn.setAttribute("aria-expanded", "true");
    document.body.classList.add("sidebar-open");
    var first = focusables()[0];
    if (first) first.focus();
  }

  function closeSidebar() {
    if (!sidebar) return;
    sidebar.classList.remove("is-open");
    sidebar.inert = true;
    sidebar.setAttribute("aria-hidden", "true");
    if (backdrop) backdrop.hidden = true;
    if (openBtn) openBtn.setAttribute("aria-expanded", "false");
    document.body.classList.remove("sidebar-open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
    var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reducedMotion) {
      finishCloseSidebar();
    } else {
      hideSidebarTimer = setTimeout(finishCloseSidebar, 250);
    }
  }

  if (sidebar) {
    sidebar.addEventListener("transitionend", function (event) {
      if (event.target === sidebar && event.propertyName === "transform") {
        finishCloseSidebar();
      }
    });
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

  // Invite links: the phone's share sheet where there is one, otherwise a copy.
  document.querySelectorAll("[data-share-invite]").forEach(function (button) {
    var card = button.closest(".item");
    var field = card.querySelector("[data-invite-link]");
    var status = card.querySelector("[data-share-status]");
    var canShare = !!navigator.share && window.matchMedia("(pointer: coarse)").matches;
    if (!canShare) button.textContent = "Copy link";
    button.hidden = false;
    field.addEventListener("focus", function () { field.select(); });
    button.addEventListener("click", function () {
      if (canShare) {
        navigator.share({ text: "Share gift lists with me on Gifted", url: field.value }).catch(function () {});
        return;
      }
      var copied = navigator.clipboard ? navigator.clipboard.writeText(field.value) : Promise.reject();
      copied.then(function () {
        status.textContent = "Copied. Send it to one person.";
      }).catch(function () {
        field.focus();
        field.select();
        status.textContent = "Press and hold the link to copy it.";
      });
    });
  });

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
    });
  }
})();
