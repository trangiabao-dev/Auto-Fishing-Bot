(function () {
  "use strict";

  var root = document.documentElement;
  var shell = document.getElementById("app-shell");
  var counterPill = document.getElementById("counter-pill");
  var heroHeader = document.querySelector(".hero-header");
  var paneFarm = document.getElementById("pane-farm");

  var ELEMENT_ICONS = {
    element_pyro: "🔥",
    element_electro: "⚡",
    element_hydro: "💧",
    element_cryo: "❄️",
    element_anemo: "🍃",
    element_dendro: "🌱",
    element_geo: "✨"
  };

  /* 1. Ánh sáng viền kính bám chuột cho cả Full Mode & Mini Mode */
  if (shell) {
    shell.addEventListener("pointermove", function (e) {
      if (document.hidden) return;
      var card = e.target && e.target.closest ? e.target.closest(".card") : null;
      if (!card) return;
      var rect = card.getBoundingClientRect();
      card.style.setProperty("--mx", (e.clientX - rect.left).toFixed(1) + "px");
      card.style.setProperty("--my", (e.clientY - rect.top).toFixed(1) + "px");
    });

    /* Micro-ripple nhẹ khi bấm nút CTA */
    shell.addEventListener("click", function (e) {
      var btn = e.target && e.target.closest ? e.target.closest(".cta-btn") : null;
      if (!btn) return;
      var rect = btn.getBoundingClientRect();
      var rip = document.createElement("span");
      rip.className = "btn-ripple";
      var sz = Math.max(rect.width, rect.height) * 0.5;
      rip.style.width = sz + "px";
      rip.style.height = sz + "px";
      rip.style.left = (e.clientX - rect.left - sz * 0.5) + "px";
      rip.style.top = (e.clientY - rect.top - sz * 0.5) + "px";
      btn.appendChild(rip);
      setTimeout(function () {
        if (rip.parentNode) rip.parentNode.removeChild(rip);
      }, 480);
    });
  }

  /* 2. Nhịp quét sáng Vision khi đổi chủ đề hoặc phong cách con */
  if (heroHeader && typeof MutationObserver !== "undefined") {
    var lastThemeKey = (root.getAttribute("data-theme") || "") + ":" + (root.getAttribute("data-theme-variant") || "");
    new MutationObserver(function () {
      var nextKey = (root.getAttribute("data-theme") || "") + ":" + (root.getAttribute("data-theme-variant") || "");
      if (!nextKey || nextKey === lastThemeKey) return;
      lastThemeKey = nextKey;
      heroHeader.classList.remove("theme-resonance");
      void heroHeader.offsetWidth;
      heroHeader.classList.add("theme-resonance");
    }).observe(root, { attributes: true, attributeFilter: ["data-theme", "data-theme-variant"] });
  }

  /* 3. Hiệu ứng thưởng Dopamine khi đếm cá / thu hoạch tăng (có Combo 5x) */
  var catchStreak = 0;
  if (counterPill && heroHeader && typeof MutationObserver !== "undefined") {
    new MutationObserver(function () {
      if (!counterPill.classList.contains("pop-anim")) return;

      catchStreak += 1;
      var isCombo = catchStreak % 5 === 0;
      var isFarm = !!(paneFarm && !paneFarm.classList.contains("hidden"));
      var curTheme = root.getAttribute("data-theme") || "";
      var elIcon = ELEMENT_ICONS[curTheme];

      heroHeader.classList.remove("catch-flash");
      void heroHeader.offsetWidth;
      heroHeader.classList.add("catch-flash");

      var badge = document.createElement("span");
      badge.className = "dopamine-float" + (isCombo ? " is-combo" : "");
      if (isCombo) {
        badge.textContent = (elIcon || "✨") + " COMBO x" + catchStreak + "!";
      } else {
        badge.textContent = "+1 " + (elIcon || (isFarm ? "🧺" : "🐟"));
      }

      heroHeader.appendChild(badge);
      setTimeout(function () {
        if (badge.parentNode) badge.parentNode.removeChild(badge);
      }, 980);
    }).observe(counterPill, { attributes: true, attributeFilter: ["class"] });
  }
})();