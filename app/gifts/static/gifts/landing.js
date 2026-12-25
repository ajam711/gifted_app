/* The signed-out page: its tabs, and the sample screens people can tap. */
(function () {
  var root = document.documentElement;
  var dock = document.querySelector(".lp-dock");
  if (!dock) return;

  /* ---- Tabs ----
     There is one row of tabs. It stands on the window, and sticks over the
     bar's title once the page scrolls past. */
  var list = dock.querySelector(".lp-tabs");
  var tabs = Array.prototype.slice.call(list.querySelectorAll('[role="tab"]'));
  var panels = tabs.map(function (tab) {
    return document.getElementById(tab.getAttribute("aria-controls"));
  });
  var line = document.getElementById("lp-line");
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  var on = 0;
  var stuck = false;

  function dockTop() {
    return parseFloat(getComputedStyle(dock).top) || 0;
  }

  // On a phone the stuck row is wider than its space, so center the open tab.
  function keepInView() {
    if (list.scrollWidth <= list.clientWidth) return;
    var tab = tabs[on].getBoundingClientRect();
    var row = list.getBoundingClientRect();
    list.scrollTo({
      left: list.scrollLeft + tab.left - row.left - (row.width - tab.width) / 2,
      behavior: calm.matches ? "auto" : "smooth",
    });
  }

  function show(index) {
    on = (index + tabs.length) % tabs.length;
    tabs.forEach(function (tab, i) {
      tab.setAttribute("aria-selected", i === on ? "true" : "false");
      tab.tabIndex = i === on ? 0 : -1;
      panels[i].classList.toggle("is-open", i === on);
    });
    keepInView();
    // From further down, bring the window's top back to just under the bar.
    var top = line.getBoundingClientRect().top + window.scrollY - dockTop() + 1;
    if (window.scrollY > top) window.scrollTo(0, top);
  }

  tabs.forEach(function (tab, i) {
    tab.addEventListener("click", function () { show(i); });
  });

  list.addEventListener("keydown", function (event) {
    var next = { ArrowRight: on + 1, ArrowLeft: on - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    show(next);
    tabs[on].focus({ preventScroll: true });
  });

  function onScroll() {
    var now = line.getBoundingClientRect().top < dockTop();
    if (now !== stuck) {
      stuck = now;
      root.classList.toggle("lp-stuck", stuck);
      window.requestAnimationFrame(keepInView);
    }
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll);
  onScroll();

  /* ---- Sample screens ----
     Each tap swaps what a phone shows for one of the <template>s in
     landing/_states.html. Claiming never touches Theo's phone. */
  var FLOWS = {
    claim: {
      claim: { maya: "claimed" },
      unclaim: { maya: "open" },
      ask: { maya: "asking" },
      give: { maya: "given", theo: "delivered" },
      reset: { maya: "open", theo: "liked" },
    },
    deliver: {
      claim: { maya: "claimed" },
      unclaim: { maya: "open" },
      ask: { maya: "asking" },
      give: { maya: "given", theo: "delivered" },
      reset: { maya: "claimed", theo: "liked" },
    },
    suggest: {
      save: { maya: "waiting", theo: "pending" },
      like: { maya: "ready", theo: "yes" },
      dislike: { maya: "no", theo: "no" },
      reset: { maya: "form", theo: "before" },
    },
  };
  var SAY = {
    claim: "Stamped. Nothing changed on Theo's phone.",
    unclaim: "Unclaimed. Theo never knew.",
    ask: "Theo still can't tell. One more tap.",
    give: "Delivered. Now Theo sees it, from Maya.",
    save: "Sent to Theo. Now you're Theo: like it or not?",
    like: "Liked. Maya can stamp it now.",
    dislike: "Not for Theo, and Maya knows before buying.",
  };
  var LAST = ["give", "like", "dislike"];

  document.querySelectorAll("[data-demo]").forEach(function (demo) {
    var line = demo.querySelector("[data-try]");
    var first = line.textContent;
    demo.addEventListener("click", function (event) {
      var button = event.target.closest("[data-do]");
      var act = button && button.getAttribute("data-do");
      var next = act && FLOWS[demo.getAttribute("data-demo")][act];
      if (!next) return;
      Object.keys(next).forEach(function (phone) {
        var state = document.getElementById("lp-" + phone + "-" + next[phone]);
        demo.querySelector('[data-slot="' + phone + '"]').replaceChildren(state.content.cloneNode(true));
      });
      demo.classList.toggle("lp-just-stamped", act === "claim");
      line.textContent = act === "reset" ? first : SAY[act];
      if (LAST.indexOf(act) >= 0) {
        var again = document.createElement("button");
        again.type = "button";
        again.setAttribute("data-do", "reset");
        again.textContent = "Start over";
        line.append(" ", again);
      }
      // The pressed button is gone, so hand focus to the next one.
      var phone = act === "save" ? "theo" : "maya";
      var focus = demo.querySelector('[data-slot="' + phone + '"] [data-do]') || line.querySelector("button");
      if (focus) focus.focus({ preventScroll: true });
    });
  });

  /* ---- Themes ---- */
  var themes = document.querySelectorAll(".lp-theme");
  var shot = document.getElementById("lp-shot");
  themes.forEach(function (theme) {
    theme.addEventListener("click", function () {
      themes.forEach(function (other) {
        other.setAttribute("aria-pressed", other === theme ? "true" : "false");
      });
      var name = theme.querySelector(".lp-name").textContent;
      shot.src = theme.getAttribute("data-shot");
      shot.alt = "Theo's list on Maya's phone, in " + name;
      document.getElementById("lp-shot-name").textContent = "Maya's phone, in " + name;
    });
  });
})();
