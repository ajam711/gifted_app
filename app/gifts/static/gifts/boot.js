/* Puts the saved theme on the page before anything is drawn. base.html loads it
   in the head without "defer", so nobody sees the default theme flash first.
   A file, because the Content-Security-Policy refuses scripts inside a page. */
(function () {
  try {
    var colors = { swallowtail: "#F7EEDB", keepsake: "#F2EFE9", dark: "#0B0C10", retro: "#F4ECD8", postmark: "#F4ECD8", forge: "#1B1916", christmas: "#0D2A21" };
    var theme = "";
    try { theme = localStorage.getItem("gifted-theme") || ""; } catch (err) {}
    if (!theme) {
      var match = document.cookie.match(/(?:^|; )gifted-theme=([^;]*)/);
      if (match) theme = decodeURIComponent(match[1]);
    }
    if (!colors[theme]) theme = "postmark";
    var accent = "";
    try { accent = localStorage.getItem("gifted-accent") || ""; } catch (err) {}
    // Swallowtail's own color choice; the other themes use the accent.
    var paints = { cream: "#F7EEDB", sky: "#BFDCF3", teal: "#0F4450" };
    var color = "";
    try { color = localStorage.getItem("gifted-color") || ""; } catch (err) {}
    if (!paints[color]) color = "cream";
    document.documentElement.setAttribute("data-color", color);
    document.documentElement.setAttribute("data-theme", theme);
    if (accent) document.documentElement.setAttribute("data-accent", accent);
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "swallowtail" ? paints[color] : colors[theme]);
  } catch (err) {}
})();
