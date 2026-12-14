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

  var ALL_BUTTON_SELECTOR =
    ".cta-btn, .tool-btn, .seg-btn, .ctrl-btn, .mini-pill-btn, .soft-chip-btn, " +
    ".pager-btn, .mascot-play-btn, .theme-more-btn, .btn-add-fruit, .btn-restore-log, " +
    ".tp-save, .tp-cancel, .tp-toggle-row, .theme-opt, .mascot-opt, .logstyle-opt, " +
    ".variant-chip, .mut-pill, .char-dd-trigger, .char-dd-item, .log-tab-btn, #modal-ok, #modal-cancel";

  /* ==================== LÕI LẤP LÁNH TINH LINH (0% CPU IDLE) ==================== */
  var fxCanvas = null;
  var fxCtx = null;
  var cW = 430, cH = 525;
  var particles = [];
  var rings = [];
  var rafId = null;
  var lastTs = 0;
  var lastTrailX = -999, lastTrailY = -999;
  var MAX_PARTICLES = 48;
  var reducedMotion = !!(
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );

  var cachedColors = ["#63dcff", "#fff3c4", "#ffffff"];

  function refreshStarlightPalette() {
    var cs = getComputedStyle(root);
    var accent = (cs.getPropertyValue("--accent") || "#63dcff").trim();
    var amber = (cs.getPropertyValue("--log-amber") || "#ffe694").trim();
    var ink = (cs.getPropertyValue("--ink") || "#ffffff").trim();
    cachedColors = [accent || "#63dcff", amber || "#ffe694", ink || "#ffffff"];
  }

  function ensureCanvas() {
    if (fxCanvas || !shell) return;
    fxCanvas = document.getElementById("starlight-fx-canvas");
    if (!fxCanvas) {
      fxCanvas = document.createElement("canvas");
      fxCanvas.id = "starlight-fx-canvas";
      fxCanvas.className = "starlight-fx-canvas";
      fxCanvas.setAttribute("aria-hidden", "true");
      shell.appendChild(fxCanvas);
    }
    fxCtx = fxCanvas.getContext("2d");
    syncCanvasSize();
  }

  function syncCanvasSize() {
    if (!fxCanvas || !fxCtx || !shell) return;
    var cw = Math.max(300, Math.round(shell.clientWidth || 430));
    var ch = Math.max(180, Math.round(shell.clientHeight || 525));
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var rw = Math.round(cw * dpr);
    var rh = Math.round(ch * dpr);
    if (fxCanvas.width !== rw || fxCanvas.height !== rh) {
      cW = cw;
      cH = ch;
      fxCanvas.width = rw;
      fxCanvas.height = rh;
      fxCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
  }

  function canAnimate() {
    return !reducedMotion && !document.hidden && !document.body.classList.contains("fx-paused");
  }

  function startStarlightLoop() {
    if (rafId !== null || !canAnimate()) return;
    ensureCanvas();
    if (!fxCtx) return;
    lastTs = 0;
    rafId = requestAnimationFrame(tickStarlight);
  }

  function stopStarlightLoop() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    if (fxCtx) fxCtx.clearRect(0, 0, cW, cH);
  }

  function spawnStar(x, y, opts) {
    if (!canAnimate()) return;
    var o = opts || {};
    var ang = o.angle !== undefined ? o.angle : (Math.random() * Math.PI * 2);
    var spd = o.speed !== undefined ? o.speed : (8 + Math.random() * 18);
    particles.push({
      x: x + (Math.random() - 0.5) * (o.jitter || 4),
      y: y + (Math.random() - 0.5) * (o.jitter || 4),
      vx: Math.cos(ang) * spd,
      vy: Math.sin(ang) * spd - (o.lift !== undefined ? o.lift : 10),
      size: o.size || (2.4 + Math.random() * 2.6),
      rot: Math.random() * Math.PI,
      vRot: (Math.random() - 0.5) * 3.8,
      life: 0,
      maxLife: o.maxLife || (0.42 + Math.random() * 0.28),
      kind: o.kind || (Math.random() < 0.68 ? "star4" : "mote"),
      color: o.color || cachedColors[Math.floor(Math.random() * cachedColors.length)]
    });
    if (particles.length > MAX_PARTICLES) {
      particles.splice(0, particles.length - MAX_PARTICLES);
    }
    startStarlightLoop();
  }

  function spawnClickBurst(x, y, count) {
    if (!canAnimate()) return;
    var n = count || 7;
    for (var i = 0; i < n; i++) {
      var a = (Math.PI * 2 * i) / n + (Math.random() - 0.5) * 0.45;
      spawnStar(x, y, {
        angle: a,
        speed: 24 + Math.random() * 34,
        lift: 6,
        jitter: 2,
        size: 2.8 + Math.random() * 2.8,
        maxLife: 0.46 + Math.random() * 0.24,
        kind: i % 3 === 0 ? "mote" : "star4"
      });
    }
    rings.push({
      x: x, y: y, r: 3, maxR: 22, life: 0, maxLife: 0.36, color: cachedColors[0]
    });
    if (rings.length > 6) rings.shift();
    startStarlightLoop();
  }

  function drawStar4(ctx, x, y, r, rot, color, alpha) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(rot);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(0, -r);
    ctx.quadraticCurveTo(r * 0.16, -r * 0.16, r, 0);
    ctx.quadraticCurveTo(r * 0.16, r * 0.16, 0, r);
    ctx.quadraticCurveTo(-r * 0.16, r * 0.16, -r, 0);
    ctx.quadraticCurveTo(-r * 0.16, -r * 0.16, 0, -r);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function tickStarlight(ts) {
    if (!canAnimate() || (particles.length === 0 && rings.length === 0)) {
      stopStarlightLoop();
      return;
    }
    if (!lastTs) lastTs = ts;
    var dt = Math.min(0.05, Math.max(0.001, (ts - lastTs) / 1000));
    lastTs = ts;

    fxCtx.clearRect(0, 0, cW, cH);

    for (var r = rings.length - 1; r >= 0; r--) {
      var rg = rings[r];
      rg.life += dt;
      if (rg.life >= rg.maxLife) { rings.splice(r, 1); continue; }
      var rp = rg.life / rg.maxLife;
      var rad = rg.r + (rg.maxR - rg.r) * (1 - Math.pow(1 - rp, 2));
      fxCtx.save();
      fxCtx.globalAlpha = (1 - rp) * 0.45;
      fxCtx.strokeStyle = rg.color;
      fxCtx.lineWidth = 1.2;
      fxCtx.beginPath();
      fxCtx.arc(rg.x, rg.y, rad, 0, Math.PI * 2);
      fxCtx.stroke();
      fxCtx.restore();
    }

    for (var i = particles.length - 1; i >= 0; i--) {
      var p = particles[i];
      p.life += dt;
      if (p.life >= p.maxLife) { particles.splice(i, 1); continue; }
      var prog = p.life / p.maxLife;
      p.vx *= 0.94;
      p.vy = p.vy * 0.94 - 8 * dt;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.rot += p.vRot * dt;

      var alpha = prog < 0.2 ? (prog / 0.2) : (1 - (prog - 0.2) / 0.8);
      var scale = prog < 0.25 ? (0.65 + prog * 1.6) : (1.05 - prog * 0.55);

      if (p.kind === "star4") {
        drawStar4(fxCtx, p.x, p.y, p.size * scale, p.rot, p.color, alpha * 0.92);
      } else {
        fxCtx.save();
        fxCtx.globalAlpha = alpha * 0.78;
        fxCtx.fillStyle = p.color;
        fxCtx.beginPath();
        fxCtx.arc(p.x, p.y, Math.max(0.7, p.size * 0.42 * scale), 0, Math.PI * 2);
        fxCtx.fill();
        fxCtx.restore();
      }
    }

    if (particles.length > 0 || rings.length > 0) {
      rafId = requestAnimationFrame(tickStarlight);
    } else {
      stopStarlightLoop();
    }
  }

  function triggerRippleOnButton(btn, clientX, clientY) {
    if (!btn || btn.disabled) return;
    var rect = btn.getBoundingClientRect();
    var rip = document.createElement("span");
    rip.className = "btn-ripple";
    var sz = Math.max(rect.width, rect.height) * 0.55;
    rip.style.width = sz + "px";
    rip.style.height = sz + "px";
    rip.style.left = (clientX - rect.left - sz * 0.5) + "px";
    rip.style.top = (clientY - rect.top - sz * 0.5) + "px";
    btn.appendChild(rip);
    setTimeout(function () {
      if (rip.parentNode) rip.parentNode.removeChild(rip);
    }, 500);
  }

  function pulseClass(node, cls, ms) {
    if (!node) return;
    node.classList.remove(cls);
    void node.offsetWidth;
    node.classList.add(cls);
    setTimeout(function () { node.classList.remove(cls); }, ms || 420);
  }

  window.StarlightFX = {
    burst: spawnClickBurst,
    spark: spawnStar
  };

  if (shell) {
    refreshStarlightPalette();

    shell.addEventListener("pointermove", function (e) {
      if (!canAnimate()) return;

      var spotTarget = e.target && e.target.closest
        ? e.target.closest(".card, .char-dd-trigger, .char-dd-item")
        : null;
      if (spotTarget) {
        var sRect = spotTarget.getBoundingClientRect();
        spotTarget.style.setProperty("--mx", (e.clientX - sRect.left).toFixed(1) + "px");
        spotTarget.style.setProperty("--my", (e.clientY - sRect.top).toFixed(1) + "px");
      }

      var shRect = shell.getBoundingClientRect();
      var lx = e.clientX - shRect.left;
      var ly = e.clientY - shRect.top;
      var inDropdown = !!(e.target && e.target.closest && e.target.closest("#char-dd-menu"));
      var stepDist = inDropdown ? 11 : 17;

      if (Math.hypot(lx - lastTrailX, ly - lastTrailY) >= stepDist) {
        lastTrailX = lx;
        lastTrailY = ly;
        spawnStar(lx, ly, {
          size: inDropdown ? (2.6 + Math.random() * 2.6) : (2.1 + Math.random() * 2.3),
          maxLife: inDropdown ? 0.56 : 0.48,
          jitter: inDropdown ? 6 : 5
        });
      }
    });

    shell.addEventListener("pointerleave", function () {
      lastTrailX = -999;
      lastTrailY = -999;
    });

    /* Hiệu ứng bật/tắt & sóng kính đồng bộ trên TOÀN BỘ các nút */
    shell.addEventListener("click", function (e) {
      var btn = e.target && e.target.closest ? e.target.closest(ALL_BUTTON_SELECTOR) : null;
      if (!btn || btn.disabled) return;

      var shRect = shell.getBoundingClientRect();
      var lx = e.clientX - shRect.left;
      var ly = e.clientY - shRect.top;

      triggerRippleOnButton(btn, e.clientX, e.clientY);

      if (btn.classList.contains("tp-toggle-row")) {
        pulseClass(btn, "fx-toggle-pop", 440);
        spawnClickBurst(lx, ly, 7);
        return;
      }

      if (
        btn.classList.contains("mini-pill-btn") ||
        btn.classList.contains("mut-pill") ||
        btn.classList.contains("pager-btn") ||
        btn.classList.contains("mascot-play-btn") ||
        btn.classList.contains("tool-btn")
      ) {
        pulseClass(btn, "fx-btn-pop", 360);
      }

      var count = btn.classList.contains("cta-btn") ? 9 : (btn.classList.contains("char-dd-item") ? 8 : 6);
      spawnClickBurst(lx, ly, count);
    });

    if (typeof ResizeObserver !== "undefined") {
      new ResizeObserver(syncCanvasSize).observe(shell);
    }
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        particles.length = 0;
        rings.length = 0;
        stopStarlightLoop();
      }
    });
  }

  /* Quét sáng Vision & cập nhật bảng màu sao khi đổi chủ đề */
  if (heroHeader && typeof MutationObserver !== "undefined") {
    var lastThemeKey = (root.getAttribute("data-theme") || "") + ":" + (root.getAttribute("data-theme-variant") || "");
    new MutationObserver(function () {
      var nextKey = (root.getAttribute("data-theme") || "") + ":" + (root.getAttribute("data-theme-variant") || "");
      if (!nextKey || nextKey === lastThemeKey) return;
      lastThemeKey = nextKey;
      refreshStarlightPalette();
      heroHeader.classList.remove("theme-resonance");
      void heroHeader.offsetWidth;
      heroHeader.classList.add("theme-resonance");
    }).observe(root, { attributes: true, attributeFilter: ["data-theme", "data-theme-variant"] });
  }

  /* Thưởng Dopamine khi đếm cá / thu hoạch tăng */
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
      badge.textContent = isCombo
        ? (elIcon || "✨") + " COMBO x" + catchStreak + "!"
        : "+1 " + (elIcon || (isFarm ? "🧺" : "🐟"));

      heroHeader.appendChild(badge);
      setTimeout(function () {
        if (badge.parentNode) badge.parentNode.removeChild(badge);
      }, 980);

      if (shell) {
        var pillRect = counterPill.getBoundingClientRect();
        var shRect = shell.getBoundingClientRect();
        spawnClickBurst(
          pillRect.left - shRect.left + pillRect.width * 0.5,
          pillRect.top - shRect.top + pillRect.height * 0.5,
          isCombo ? 14 : 7
        );
      }
    }).observe(counterPill, { attributes: true, attributeFilter: ["class"] });
  }
})();
