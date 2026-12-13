(function () {
  "use strict";

  var shell = document.getElementById("app-shell");
  var counterPill = document.getElementById("counter-pill");
  var heroHeader = document.querySelector(".hero-header");
  var paneFarm = document.getElementById("pane-farm");

  /* 1. Ánh sáng viền kính đi theo con trỏ chuột (tự tắt khi ẩn app hoặc Mini Mode) */
  if (shell) {
    shell.addEventListener("pointermove", function (e) {
      if (document.hidden || shell.classList.contains("is-mini")) return;
      var card = e.target && e.target.closest ? e.target.closest(".card") : null;
      if (!card) return;
      var rect = card.getBoundingClientRect();
      card.style.setProperty("--mx", (e.clientX - rect.left).toFixed(1) + "px");
      card.style.setProperty("--my", (e.clientY - rect.top).toFixed(1) + "px");
    });
  }

  /* 2. Hiệu ứng thưởng Dopamine khi đếm cá / thu hoạch tăng (có Combo 5x) */
  var catchStreak = 0;
  if (counterPill && heroHeader && typeof MutationObserver !== "undefined") {
    new MutationObserver(function () {
      if (!counterPill.classList.contains("pop-anim")) return;

      catchStreak += 1;
      var isCombo = catchStreak % 5 === 0;
      var isFarm = !!(paneFarm && !paneFarm.classList.contains("hidden"));

      heroHeader.classList.remove("catch-flash");
      void heroHeader.offsetWidth;
      heroHeader.classList.add("catch-flash");

      var badge = document.createElement("span");
      badge.className = "dopamine-float" + (isCombo ? " is-combo" : "");
      if (isCombo) {
        badge.textContent = "✨ COMBO x" + catchStreak + "!";
      } else {
        badge.textContent = isFarm ? "+1 🧺" : "+1 🐟";
      }

      heroHeader.appendChild(badge);
      setTimeout(function () {
        if (badge.parentNode) badge.parentNode.removeChild(badge);
      }, 980);
    }).observe(counterPill, { attributes: true, attributeFilter: ["class"] });
  }
})();