(function (global) {
  "use strict";

  var root = document.documentElement;
  var shell = document.getElementById("app-shell");
  var heroHeader = document.querySelector(".hero-header");
  var hdrCanvas = document.getElementById("elemental-header-canvas");
  var ambCanvas = document.getElementById("elemental-ambient-canvas");
  if (!shell || !heroHeader || !hdrCanvas || !ambCanvas) return;

  var hCtx = hdrCanvas.getContext("2d");
  var aCtx = ambCanvas.getContext("2d");
  if (!hCtx || !aCtx) return;

  var _scenes = {};
  var rafId = null;
  var lastTs = 0;
  var tSec = 0;

  var hW = 430, hH = 104;
  var aW = 430, aH = 525;

  /* 16 hạt nguyên tố siêu nhẹ chạy xuyên phần dưới .workspace */
  var PARTICLE_COUNT = 16;
  var particles = [];
  for (var i = 0; i < PARTICLE_COUNT; i++) {
    particles.push({
      x: Math.random(),
      y: Math.random(),
      r: 1.8 + Math.random() * 2.8,
      spd: 0.032 + Math.random() * 0.048,
      drift: (Math.random() - 0.5) * 0.025,
      phase: Math.random() * Math.PI * 2,
      alpha: 0.24 + Math.random() * 0.34
    });
  }

  /* ==================== HELPERS VẼ CHI TIẾT ==================== */
  function drawMistyFogBand(ctx, w, yBase, count, speed, colInner, colOuter, t) {
    for (var i = 0; i < count; i++) {
      var span = w + 180;
      var fx = ((i * (span / count) + t * speed * (i % 2 === 0 ? 1 : 0.72)) % span) - 90;
      var fy = yBase + Math.sin(t * 0.5 + i * 1.9) * 3.5 + (i % 3 - 1) * 4.5;
      var rx = 56 + (i % 3) * 20;
      var ry = 13 + (i % 2) * 5;
      ctx.save();
      ctx.translate(fx, fy);
      ctx.scale(1, ry / rx);
      var g = ctx.createRadialGradient(0, 0, 2, 0, 0, rx);
      g.addColorStop(0, colInner);
      g.addColorStop(0.55, colOuter);
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(0, 0, rx, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  }

  function drawBranchingBolt(ctx, x0, y0, x1, y1, seed, alpha) {
    ctx.save();
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    var pts = [{ x: x0, y: y0 }];
    var segs = 6;
    for (var i = 1; i < segs; i++) {
      var f = i / segs;
      var jitter = Math.sin(seed * 17.3 + i * 9.7) * 9.5;
      pts.push({ x: x0 + (x1 - x0) * f + jitter, y: y0 + (y1 - y0) * f });
    }
    pts.push({ x: x1, y: y1 });

    ctx.strokeStyle = "rgba(196, 146, 255, " + (alpha * 0.55).toFixed(3) + ")";
    ctx.lineWidth = 4.2;
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    for (var j = 1; j < pts.length; j++) ctx.lineTo(pts[j].x, pts[j].y);
    ctx.stroke();

    ctx.strokeStyle = "rgba(252, 244, 255, " + alpha.toFixed(3) + ")";
    ctx.lineWidth = 1.4;
    ctx.stroke();

    var bIdx = 2;
    ctx.strokeStyle = "rgba(232, 206, 255, " + (alpha * 0.72).toFixed(3) + ")";
    ctx.lineWidth = 1.0;
    ctx.beginPath();
    ctx.moveTo(pts[bIdx].x, pts[bIdx].y);
    ctx.lineTo(pts[bIdx].x + 11, pts[bIdx].y + 10);
    ctx.lineTo(pts[bIdx].x + 16, pts[bIdx].y + 20);
    ctx.stroke();
    ctx.restore();
  }

  function drawPetal(ctx, x, y, r, rot, col, alpha) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(rot);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.ellipse(0, 0, r * 1.25, r * 0.65, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawDendroSpores(ctx, w, h, topClip, t, list, colCore, colHalo) {
    for (var i = 0; i < list.length; i++) {
      var p = list[i];
      var prog = (p.y - t * p.spd * 0.72) % 1;
      if (prog < 0) prog += 1;
      var y = topClip + prog * (h - topClip);
      var x = ((p.x + Math.sin(t * 0.95 + p.phase) * 0.032 + t * p.drift * 0.5) % 1 + 1) % 1 * w;
      var tw = 0.55 + 0.45 * Math.sin(t * 2.2 + p.phase);
      var a = p.alpha * tw * Math.min(1, prog * 5, (1 - prog) * 5);

      var g = ctx.createRadialGradient(x, y, 0.3, x, y, p.r * 2.4);
      g.addColorStop(0.0, colCore.replace("A", a.toFixed(3)));
      g.addColorStop(0.5, colHalo.replace("A", (a * 0.52).toFixed(3)));
      g.addColorStop(1.0, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(x, y, p.r * 2.4, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  /* ==================== ĐĂNG KÝ TIỂU CẢNH NGUYÊN TỐ ==================== */
  function register(themeId, sceneDef) {
    if (!themeId || !sceneDef) return;
    _scenes[themeId] = sceneDef;
  }

  /* --- 1. HỎA: NÚI LỬA MỜ SƯƠNG GIỮA HEADER + PHUN TRÀO PARABOL + SƯƠNG BAY NHẸ --- */
  register("element_pyro", {
    drawHeader: function (ctx, w, h, t) {
      var cx = w * 0.51;
      var baseY = h + 6;
      var topY = h * 0.37;
      var cycle = (t % 7.2) / 7.2;
      var erupt = cycle < 0.56 ? Math.sin((cycle / 0.56) * Math.PI) : 0;

      /* Quầng ánh sáng ấm khuếch tán phía sau miệng núi */
      var halo = ctx.createRadialGradient(cx, topY + 2, 2, cx, topY + 6, 68 + erupt * 18);
      halo.addColorStop(0.0, "rgba(255, 198, 128, " + (0.34 + erupt * 0.24).toFixed(3) + ")");
      halo.addColorStop(0.45, "rgba(235, 108, 66, " + (0.16 + erupt * 0.14).toFixed(3) + ")");
      halo.addColorStop(1.0, "rgba(235, 108, 66, 0)");
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(cx, topY + 6, 86, 0, Math.PI * 2);
      ctx.fill();

      /* Dãy núi xa mờ sương hai bên */
      var farG = ctx.createLinearGradient(0, h * 0.45, 0, h);
      farG.addColorStop(0, "rgba(68, 34, 38, 0.36)");
      farG.addColorStop(1, "rgba(130, 62, 52, 0.08)");
      ctx.fillStyle = farG;
      ctx.beginPath();
      ctx.moveTo(-10, baseY);
      ctx.quadraticCurveTo(w * 0.18, h * 0.58, w * 0.38, h * 0.72);
      ctx.quadraticCurveTo(w * 0.68, h * 0.54, w * 0.90, h * 0.68);
      ctx.lineTo(w + 10, baseY);
      ctx.closePath();
      ctx.fill();

      /* Khói nhiệt mờ bốc nhẹ từ miệng núi */
      for (var sm = 0; sm < 4; sm++) {
        var sp = ((t * 0.16 + sm * 0.25) % 1);
        var sx = cx + Math.sin(sp * 4.2 + sm) * 10 + sp * 14;
        var sy = topY - 2 - sp * 34;
        var sr = 8 + sp * 16;
        var sa = (1 - sp) * (0.12 + erupt * 0.06);
        var sg = ctx.createRadialGradient(sx, sy, 1, sx, sy, sr);
        sg.addColorStop(0, "rgba(255, 190, 152, " + sa.toFixed(3) + ")");
        sg.addColorStop(1, "rgba(140, 72, 64, 0)");
        ctx.fillStyle = sg;
        ctx.beginPath();
        ctx.arc(sx, sy, sr, 0, Math.PI * 2);
        ctx.fill();
      }

      /* Thân núi lửa mờ sương giữa header (miệng hẹp tự nhiên ~22px, không vết trắng) */
      var vG = ctx.createLinearGradient(cx, topY, cx, h);
      vG.addColorStop(0.0, "rgba(56, 26, 30, 0.56)");
      vG.addColorStop(0.58, "rgba(74, 34, 36, 0.44)");
      vG.addColorStop(1.0, "rgba(168, 86, 62, 0.10)");
      ctx.fillStyle = vG;
      ctx.beginPath();
      ctx.moveTo(cx - 104, baseY);
      ctx.bezierCurveTo(cx - 64, h * 0.78, cx - 26, h * 0.54, cx - 11, topY + 1);
      ctx.quadraticCurveTo(cx - 4, topY + 4, cx + 1, topY + 2);
      ctx.quadraticCurveTo(cx + 6, topY + 4, cx + 11, topY + 1);
      ctx.bezierCurveTo(cx + 26, h * 0.54, cx + 64, h * 0.78, cx + 104, baseY);
      ctx.closePath();
      ctx.fill();

      /* Ánh lửa ấm khuếch tán mềm từ lòng miệng núi */
      var mouthGlow = ctx.createRadialGradient(cx, topY + 3, 1, cx, topY + 3, 15 + erupt * 5);
      mouthGlow.addColorStop(0.0, "rgba(255, 186, 108, " + (0.42 + erupt * 0.28).toFixed(3) + ")");
      mouthGlow.addColorStop(0.55, "rgba(238, 96, 54, " + (0.20 + erupt * 0.16).toFixed(3) + ")");
      mouthGlow.addColorStop(1.0, "rgba(238, 96, 54, 0)");
      ctx.fillStyle = mouthGlow;
      ctx.beginPath();
      ctx.ellipse(cx, topY + 3, 16 + erupt * 4, 8 + erupt * 2, 0, 0, Math.PI * 2);
      ctx.fill();

      /* 9 tia dung nham parabol phun mượt theo chu kỳ ~7.2s */
      if (cycle < 0.68) {
        var sparkSeeds = [-0.88, -0.62, -0.40, -0.18, 0.06, 0.28, 0.50, 0.72, 0.92];
        for (var k = 0; k < sparkSeeds.length; k++) {
          var delay = (k % 3) * 0.06;
          var p = (cycle - delay) / 0.52;
          if (p <= 0 || p >= 1) continue;
          var dir = sparkSeeds[k];
          var vx = dir * (48 + (k % 3) * 14);
          var vy = -(34 + (k % 4) * 8);
          var grav = 86;

          var px = cx + dir * 4 + vx * p;
          var py = topY + 2 + vy * p + 0.5 * grav * p * p;
          var pPrev = Math.max(0, p - 0.11);
          var ox = cx + dir * 4 + vx * pPrev;
          var oy = topY + 2 + vy * pPrev + 0.5 * grav * pPrev * pPrev;

          var fade = Math.sin(p * Math.PI) * 0.88;
          var tg = ctx.createLinearGradient(ox, oy, px, py);
          tg.addColorStop(0, "rgba(255, 114, 58, 0)");
          tg.addColorStop(0.6, "rgba(255, 158, 78, " + (fade * 0.65).toFixed(3) + ")");
          tg.addColorStop(1, "rgba(255, 240, 182, " + fade.toFixed(3) + ")");
          ctx.strokeStyle = tg;
          ctx.lineWidth = 1.65;
          ctx.lineCap = "round";
          ctx.beginPath();
          ctx.moveTo(ox, oy);
          ctx.lineTo(px, py);
          ctx.stroke();

          ctx.fillStyle = "rgba(255, 246, 206, " + fade.toFixed(3) + ")";
          ctx.beginPath();
          ctx.arc(px, py, 1.5, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      /* 7 cụm sương mù mỏng bay ngang chân núi */
      drawMistyFogBand(
        ctx, w, h * 0.78, 7, 9.5,
        "rgba(255, 198, 166, 0.14)",
        "rgba(232, 134, 102, 0.05)",
        t
      );
    },

    drawAmbient: function (ctx, w, h, topClip, t, list) {
      for (var i = 0; i < list.length; i++) {
        var p = list[i];
        var prog = (p.y - t * p.spd) % 1;
        if (prog < 0) prog += 1;
        var y = topClip + prog * (h - topClip);
        var x = ((p.x + Math.sin(t * 0.85 + p.phase) * 0.035 + t * p.drift) % 1 + 1) % 1 * w;
        var tw = 0.55 + 0.45 * Math.sin(t * 2.4 + p.phase);
        var a = p.alpha * tw * Math.min(1, prog * 5, (1 - prog) * 5);

        var g = ctx.createRadialGradient(x, y, 0.4, x, y, p.r * 2.4);
        g.addColorStop(0, "rgba(255, 244, 194, " + a.toFixed(3) + ")");
        g.addColorStop(0.5, "rgba(255, 146, 86, " + (a * 0.55).toFixed(3) + ")");
        g.addColorStop(1, "rgba(255, 110, 62, 0)");
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(x, y, p.r * 2.4, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  });

  /* --- 2. LÔI: VÁCH ĐÁ MỜ ẢO INAZUMA + TORII + ANH ĐÀO THẦN + THUYỀN ĐẮM 1/2 + SÉT XA --- */
  register("element_electro", {
    drawHeader: function (ctx, w, h, t) {
      var farG = ctx.createLinearGradient(0, h * 0.46, 0, h);
      farG.addColorStop(0, "rgba(76, 56, 132, 0.34)");
      farG.addColorStop(1, "rgba(110, 82, 178, 0.06)");
      ctx.fillStyle = farG;
      ctx.beginPath();
      ctx.moveTo(-10, h + 4);
      ctx.lineTo(w * 0.14, h * 0.62);
      ctx.lineTo(w * 0.28, h * 0.72);
      ctx.lineTo(w * 0.44, h * 0.64);
      ctx.lineTo(w * 0.62, h + 4);
      ctx.closePath();
      ctx.fill();

      /* Mây giông chớp sáng & tia sét phân nhánh đánh xuống biển xa */
      var boltCycle = (t % 8.4) / 8.4;
      var boltAlpha = 0;
      if (boltCycle > 0.76 && boltCycle < 0.80) boltAlpha = 0.88;
      else if (boltCycle > 0.81 && boltCycle < 0.84) boltAlpha = 0.58;
      else if (boltCycle >= 0.84 && boltCycle < 0.89) boltAlpha = 0.58 * (1 - (boltCycle - 0.84) / 0.05);

      if (boltAlpha > 0.02) {
        var bx = w * 0.24;
        var flashG = ctx.createRadialGradient(bx, 10, 2, bx, 18, 56);
        flashG.addColorStop(0, "rgba(232, 206, 255, " + (boltAlpha * 0.42).toFixed(3) + ")");
        flashG.addColorStop(1, "rgba(156, 114, 245, 0)");
        ctx.fillStyle = flashG;
        ctx.beginPath();
        ctx.arc(bx, 18, 56, 0, Math.PI * 2);
        ctx.fill();

        drawBranchingBolt(ctx, bx, 6, bx - 6, h * 0.80, Math.floor(t / 8.4) + 1, boltAlpha);

        var ringP = Math.min(1, (boltCycle - 0.76) / 0.14);
        ctx.strokeStyle = "rgba(222, 194, 255, " + ((1 - ringP) * 0.65).toFixed(3) + ")";
        ctx.lineWidth = 1.3;
        ctx.beginPath();
        ctx.ellipse(bx - 6, h * 0.80, 6 + ringP * 22, 2 + ringP * 5.5, 0, 0, Math.PI * 2);
        ctx.stroke();
      }

      /* Thuyền gỗ Inazuma đắm chìm 1/2 trên mặt nước (nghiêng ~24 độ) */
      var shipX = w * 0.34;
      var shipY = h * 0.77 + Math.sin(t * 1.45) * 1.1;
      ctx.save();
      ctx.translate(shipX, shipY);
      ctx.rotate(-0.42 + Math.sin(t * 1.2) * 0.02);
      ctx.globalAlpha = 0.62;

      var hullG = ctx.createLinearGradient(-24, -10, 22, 10);
      hullG.addColorStop(0, "rgba(62, 46, 106, 0.92)");
      hullG.addColorStop(1, "rgba(42, 32, 76, 0.55)");
      ctx.fillStyle = hullG;
      ctx.beginPath();
      ctx.moveTo(-24, -5);
      ctx.quadraticCurveTo(-8, 2, 18, 4);
      ctx.lineTo(14, 13);
      ctx.quadraticCurveTo(-10, 12, -20, 4);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = "rgba(202, 178, 255, 0.42)";
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.moveTo(-24, -5);
      ctx.quadraticCurveTo(-8, 2, 18, 4);
      ctx.stroke();

      ctx.strokeStyle = "rgba(74, 56, 122, 0.88)";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(-4, 0);
      ctx.lineTo(-2, -22);
      ctx.moveTo(-2, -16);
      ctx.lineTo(9, -11);
      ctx.stroke();

      var sailWave = Math.sin(t * 3.1) * 2.2;
      ctx.fillStyle = "rgba(208, 188, 248, 0.34)";
      ctx.beginPath();
      ctx.moveTo(-2, -18);
      ctx.quadraticCurveTo(6 + sailWave, -15, 8 + sailWave, -9);
      ctx.quadraticCurveTo(2, -10, -3, -8);
      ctx.closePath();
      ctx.fill();
      ctx.restore();

      ctx.strokeStyle = "rgba(210, 186, 255, 0.28)";
      ctx.lineWidth = 1.0;
      ctx.beginPath();
      ctx.ellipse(shipX + 2, h * 0.81, 22, 3.2, 0, 0, Math.PI * 2);
      ctx.stroke();

      /* Mỏm đá Inazuma góc cạnh mờ ảo */
      var rockG = ctx.createLinearGradient(w * 0.62, h * 0.56, w * 0.62, h);
      rockG.addColorStop(0.0, "rgba(74, 54, 126, 0.58)");
      rockG.addColorStop(0.55, "rgba(58, 42, 102, 0.48)");
      rockG.addColorStop(1.0, "rgba(92, 68, 152, 0.14)");
      ctx.fillStyle = rockG;
      ctx.beginPath();
      ctx.moveTo(w * 0.42, h + 4);
      ctx.lineTo(w * 0.49, h * 0.72);
      ctx.lineTo(w * 0.56, h * 0.64);
      ctx.lineTo(w * 0.70, h * 0.61);
      ctx.lineTo(w * 0.79, h * 0.67);
      ctx.lineTo(w * 0.88, h * 0.76);
      ctx.lineTo(w * 0.94, h + 4);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = "rgba(212, 188, 255, 0.28)";
      ctx.lineWidth = 1.0;
      ctx.beginPath();
      ctx.moveTo(w * 0.49, h * 0.72);
      ctx.lineTo(w * 0.56, h * 0.64);
      ctx.lineTo(w * 0.70, h * 0.61);
      ctx.lineTo(w * 0.79, h * 0.67);
      ctx.stroke();

      /* Đèn đá Tōrō */
      var lx = w * 0.53, ly = h * 0.65;
      ctx.fillStyle = "rgba(66, 48, 114, 0.72)";
      ctx.fillRect(lx - 1.5, ly - 8, 3, 9);
      ctx.fillRect(lx - 3.5, ly - 10, 7, 2);
      var lGlow = ctx.createRadialGradient(lx, ly - 6.5, 0.5, lx, ly - 6.5, 9);
      lGlow.addColorStop(0, "rgba(255, 240, 178, 0.85)");
      lGlow.addColorStop(1, "rgba(255, 210, 130, 0)");
      ctx.fillStyle = lGlow;
      ctx.beginPath();
      ctx.arc(lx, ly - 6.5, 9, 0, Math.PI * 2);
      ctx.fill();

      /* Cổng Torii Inazuma */
      var tx = w * 0.635, ty = h * 0.62;
      ctx.save();
      ctx.fillStyle = "rgba(56, 38, 102, 0.72)";
      ctx.strokeStyle = "rgba(56, 38, 102, 0.76)";
      ctx.fillRect(tx - 11, ty - 24, 2.8, 25);
      ctx.fillRect(tx + 8.2, ty - 24, 2.8, 25);
      ctx.fillRect(tx - 14, ty - 18.5, 28, 2.2);
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(tx - 17, ty - 25.5);
      ctx.quadraticCurveTo(tx, ty - 21.5, tx + 17, ty - 25.5);
      ctx.stroke();
      ctx.restore();

      /* Cây Anh Đào Thần phát sáng bên phải cổng Torii */
      var sx = w * 0.735, sy = h * 0.64;
      ctx.strokeStyle = "rgba(62, 42, 108, 0.72)";
      ctx.lineWidth = 2.4;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(sx, sy + 1);
      ctx.quadraticCurveTo(sx - 2, sy - 10, sx + 3, sy - 18);
      ctx.moveTo(sx, sy - 10);
      ctx.lineTo(sx - 8, sy - 16);
      ctx.stroke();

      var clusters = [
        [sx - 8, sy - 18, 9, "rgba(212, 172, 255, 0.36)"],
        [sx + 2, sy - 22, 11, "rgba(232, 198, 255, 0.42)"],
        [sx + 10, sy - 17, 8, "rgba(196, 152, 255, 0.34)"],
        [sx - 1, sy - 16, 7, "rgba(246, 224, 255, 0.38)"]
      ];
      for (var c = 0; c < clusters.length; c++) {
        var cl = clusters[c];
        var cg = ctx.createRadialGradient(cl[0], cl[1], 1, cl[0], cl[1], cl[2]);
        cg.addColorStop(0, cl[3]);
        cg.addColorStop(1, "rgba(186, 140, 255, 0)");
        ctx.fillStyle = cg;
        ctx.beginPath();
        ctx.arc(cl[0], cl[1], cl[2], 0, Math.PI * 2);
        ctx.fill();
      }

      /* 6 cánh hoa anh đào tím trôi nhẹ */
      for (var k = 0; k < 6; k++) {
        var pp = ((t * 0.14 + k * 0.17) % 1);
        var px = w * 0.78 - pp * w * 0.56 + Math.sin(t * 2.1 + k * 2) * 8;
        var py = h * 0.22 + pp * h * 0.62 + Math.cos(t * 1.8 + k) * 4;
        drawPetal(ctx, px, py, 2.5, t * 1.4 + k, "#ebccff", Math.sin(pp * Math.PI) * 0.72);
      }

      /* Lớp sương tím mờ ảo chân núi */
      drawMistyFogBand(
        ctx, w, h * 0.78, 6, 8.0,
        "rgba(206, 178, 255, 0.16)",
        "rgba(146, 114, 232, 0.05)",
        t
      );
    },

    drawAmbient: function (ctx, w, h, topClip, t, list) {
      for (var i = 0; i < list.length; i++) {
        var p = list[i];
        var prog = (p.y + t * p.spd * 0.72) % 1;
        var y = topClip + prog * (h - topClip);
        var x = ((p.x + Math.sin(t * 0.9 + p.phase) * 0.04 - t * 0.014) % 1 + 1) % 1 * w;
        var a = p.alpha * Math.min(1, prog * 5, (1 - prog) * 5);
        if (i % 3 === 0) {
          ctx.fillStyle = "rgba(255, 240, 178, " + (a * 0.95).toFixed(3) + ")";
          ctx.beginPath();
          ctx.arc(x, y, p.r * 0.55, 0, Math.PI * 2);
          ctx.fill();
        } else {
          drawPetal(ctx, x, y, p.r * 0.95, t * 1.2 + p.phase, "#dfbfff", a * 0.85);
        }
      }
    }
  });

  /* --- 3. THỦY: BIỂN SÂU FONTAINE (CAUSTIC + GOD-RAYS + PHẾ TÍCH + ĐÀN 7 CÁ + CÁ ĐUỐI + 2 SỨA) --- */
  register("element_hydro", {
    drawHeader: function (ctx, w, h, t) {
      var ceilG = ctx.createLinearGradient(0, 0, 0, 26);
      ceilG.addColorStop(0, "rgba(156, 234, 255, 0.24)");
      ceilG.addColorStop(1, "rgba(72, 166, 220, 0)");
      ctx.fillStyle = ceilG;
      ctx.fillRect(0, 0, w, 26);

      /* 5 luồng tia sáng xuyên nước (god-rays) */
      for (var r = 0; r < 5; r++) {
        var rx = w * (0.14 + r * 0.18) + Math.sin(t * 0.7 + r * 1.4) * 10;
        var rw = 16 + (r % 2) * 10;
        var rayG = ctx.createLinearGradient(rx, 0, rx + 26, h);
        rayG.addColorStop(0, "rgba(164, 236, 255, 0.17)");
        rayG.addColorStop(0.65, "rgba(84, 198, 255, 0.06)");
        rayG.addColorStop(1, "rgba(50, 146, 220, 0)");
        ctx.fillStyle = rayG;
        ctx.beginPath();
        ctx.moveTo(rx - rw * 0.4, 0);
        ctx.lineTo(rx + rw * 0.6, 0);
        ctx.lineTo(rx + rw * 1.45 + 24, h);
        ctx.lineTo(rx - rw * 0.2 + 16, h);
        ctx.closePath();
        ctx.fill();
      }

      /* Phế tích vòm đá Fontaine mờ xa */
      ctx.save();
      ctx.strokeStyle = "rgba(136, 214, 255, 0.18)";
      ctx.lineWidth = 3.2;
      var ax = w * 0.28, ay = h * 0.88;
      ctx.beginPath();
      ctx.moveTo(ax - 22, ay);
      ctx.lineTo(ax - 22, ay - 26);
      ctx.arc(ax, ay - 26, 22, Math.PI, Math.PI * 1.72);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(ax + 22, ay);
      ctx.lineTo(ax + 22, ay - 16);
      ctx.stroke();
      ctx.restore();

      /* Rong biển & san hô phát quang mềm */
      ctx.save();
      ctx.lineCap = "round";
      var kelps = [
        [w * 0.08, 32, 0], [w * 0.11, 24, 1.2], [w * 0.14, 20, 2.1],
        [w * 0.84, 28, 0.8], [w * 0.88, 22, 1.9]
      ];
      for (var kp = 0; kp < kelps.length; kp++) {
        var kx = kelps[kp][0], kh = kelps[kp][1], kph = kelps[kp][2];
        var sw = Math.sin(t * 1.8 + kph) * 4.5;
        ctx.strokeStyle = kp % 2 === 0 ? "rgba(74, 210, 240, 0.28)" : "rgba(128, 232, 255, 0.22)";
        ctx.lineWidth = 2.1;
        ctx.beginPath();
        ctx.moveTo(kx, h + 2);
        ctx.quadraticCurveTo(kx + sw * 0.5, h - kh * 0.5, kx + sw, h - kh);
        ctx.stroke();
      }
      ctx.restore();

      /* Cá đuối ánh sáng (Manta Ray) */
      var mx = ((t * 15) % (w + 110)) - 55;
      var my = h * 0.44 + Math.sin(t * 1.1) * 7;
      var wing = Math.sin(t * 3.4) * 5.2;
      ctx.save();
      ctx.translate(mx, my);
      ctx.fillStyle = "rgba(148, 232, 255, 0.34)";
      ctx.beginPath();
      ctx.moveTo(15, 0);
      ctx.quadraticCurveTo(4, -12 - wing, -8, -4);
      ctx.lineTo(-22, 0);
      ctx.lineTo(-8, 4);
      ctx.quadraticCurveTo(4, 12 + wing, 15, 0);
      ctx.closePath();
      ctx.fill();
      ctx.restore();

      /* Đàn 7 cá phát quang bơi lướt */
      var schoolBaseX = ((w + 90) - ((t * 22) % (w + 160)));
      var fishOffsets = [
        [0, 0, 1.0], [16, -6, 0.85], [24, 5, 0.9], [38, -2, 0.78],
        [48, 7, 0.82], [60, -8, 0.74], [70, 2, 0.88]
      ];
      for (var f = 0; f < fishOffsets.length; f++) {
        var fo = fishOffsets[f];
        var fx = schoolBaseX + fo[0];
        var fy = h * 0.62 + fo[1] + Math.sin(t * 2.6 + f * 0.8) * 3.2;
        var fs = fo[2];
        var tailWig = Math.sin(t * 9.5 + f * 1.3) * 1.4;
        ctx.save();
        ctx.translate(fx, fy);
        ctx.scale(fs, fs);
        ctx.fillStyle = "rgba(176, 242, 255, 0.56)";
        ctx.beginPath();
        ctx.ellipse(0, 0, 4.6, 2.2, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.beginPath();
        ctx.moveTo(4.2, 0);
        ctx.lineTo(7.8, -2.4 + tailWig);
        ctx.lineTo(7.8, 2.4 + tailWig);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }

      /* 2 sứa tí hon phát sáng */
      var jellies = [
        { x: w * 0.21, y: h * 0.52, sc: 0.95, ph: 0.2 },
        { x: w * 0.66, y: h * 0.42, sc: 0.78, ph: 2.4 }
      ];
      for (var j = 0; j < jellies.length; j++) {
        var jl = jellies[j];
        var pulse = Math.sin(t * 2.6 + jl.ph);
        var jy = jl.y + Math.sin(t * 1.4 + jl.ph) * 4.5;
        ctx.save();
        ctx.translate(jl.x, jy);
        ctx.scale(jl.sc * (1 + pulse * 0.08), jl.sc * (1 - pulse * 0.06));
        ctx.fillStyle = "rgba(182, 242, 255, 0.44)";
        ctx.beginPath();
        ctx.arc(0, 0, 6.2, Math.PI, 0);
        ctx.closePath();
        ctx.fill();
        ctx.strokeStyle = "rgba(156, 232, 255, 0.38)";
        ctx.lineWidth = 0.9;
        ctx.beginPath();
        ctx.moveTo(-3, 0); ctx.quadraticCurveTo(-4 + pulse, 6, -2.5, 11);
        ctx.moveTo(0, 0);  ctx.quadraticCurveTo(pulse, 7, 0.5, 13);
        ctx.moveTo(3, 0);  ctx.quadraticCurveTo(4 - pulse, 6, 2.5, 11);
        ctx.stroke();
        ctx.restore();
      }

      /* Bọt khí nổi lên mặt nước */
      for (var b = 0; b < 8; b++) {
        var bp = (t * 0.22 + b * 0.13) % 1;
        var bx = w * (0.12 + b * 0.11) + Math.sin(t * 2.2 + b * 1.7) * 5;
        var by = h - bp * (h * 0.88);
        var br = 1.6 + (b % 3) * 1.1;
        ctx.strokeStyle = "rgba(216, 248, 255, " + (Math.sin(bp * Math.PI) * 0.65).toFixed(3) + ")";
        ctx.lineWidth = 0.95;
        ctx.beginPath();
        ctx.arc(bx, by, br, 0, Math.PI * 2);
        ctx.stroke();
      }
    },

    drawAmbient: function (ctx, w, h, topClip, t, list) {
      for (var i = 0; i < list.length; i++) {
        var p = list[i];
        var prog = (p.y - t * p.spd * 0.82) % 1;
        if (prog < 0) prog += 1;
        var y = topClip + prog * (h - topClip);
        var x = ((p.x + Math.sin(t * 1.1 + p.phase) * 0.03) % 1 + 1) % 1 * w;
        var a = p.alpha * Math.min(1, prog * 5, (1 - prog) * 5);

        if (i % 2 === 0) {
          ctx.strokeStyle = "rgba(186, 240, 255, " + (a * 0.95).toFixed(3) + ")";
          ctx.fillStyle = "rgba(116, 214, 255, " + (a * 0.24).toFixed(3) + ")";
          ctx.lineWidth = 0.95;
          ctx.beginPath();
          ctx.arc(x, y, p.r, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        } else {
          ctx.fillStyle = "rgba(156, 234, 255, " + (a * 0.85).toFixed(3) + ")";
          ctx.beginPath();
          ctx.arc(x, y, p.r * 0.58, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
  });

  /* --- 4. NHAM: TUYỆT VÂN GIÁN (TRĂNG NGÀ + 3 TẦNG ĐÁ KARST + ĐÌNH CỔ ĐÈN LỒNG + SƯƠNG THUNG LŨNG) --- */
  register("element_geo", {
    drawHeader: function (ctx, w, h, t) {
      var pulse = 0.55 + 0.45 * Math.sin(t * 1.45);

      /* Trăng ngà dịu ở khoảng trời thoáng giữa-trái */
      var moonX = w * 0.40;
      var moonY = h * 0.29;
      var mHalo = ctx.createRadialGradient(moonX, moonY, 3, moonX, moonY, 44);
      mHalo.addColorStop(0.0, "rgba(255, 246, 206, 0.44)");
      mHalo.addColorStop(0.45, "rgba(245, 204, 114, 0.16)");
      mHalo.addColorStop(1.0, "rgba(245, 204, 114, 0)");
      ctx.fillStyle = mHalo;
      ctx.beginPath();
      ctx.arc(moonX, moonY, 44, 0, Math.PI * 2);
      ctx.fill();

      var mDisc = ctx.createRadialGradient(moonX - 3, moonY - 3, 1, moonX, moonY, 12.5);
      mDisc.addColorStop(0.0, "#fffdf0");
      mDisc.addColorStop(0.72, "#fae8b4");
      mDisc.addColorStop(1.0, "rgba(242, 206, 124, 0.25)");
      ctx.fillStyle = mDisc;
      ctx.beginPath();
      ctx.arc(moonX, moonY, 12.5, 0, Math.PI * 2);
      ctx.fill();

      /* Helper vẽ cụm tán thông vách đá mảnh */
      function drawCliffPine(px, py, sc, alpha) {
        ctx.save();
        ctx.translate(px, py);
        ctx.scale(sc, sc);
        ctx.strokeStyle = "rgba(42, 33, 30, " + alpha.toFixed(2) + ")";
        ctx.fillStyle = "rgba(46, 36, 32, " + alpha.toFixed(2) + ")";
        ctx.lineWidth = 1.4;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.quadraticCurveTo(-2, -6, 1, -10);
        ctx.stroke();
        ctx.beginPath();
        ctx.ellipse(-3, -8, 6.2, 2.0, -0.14, 0, Math.PI * 2);
        ctx.ellipse(3.5, -10.5, 5.4, 1.8, 0.10, 0, Math.PI * 2);
        ctx.ellipse(0, -12.5, 4.2, 1.5, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }

      /* Tầng 1 (xa nhất): dãy đỉnh karst mờ trong sương vàng */
      var farG = ctx.createLinearGradient(0, h * 0.26, 0, h);
      farG.addColorStop(0.0, "rgba(78, 62, 50, 0.36)");
      farG.addColorStop(0.7, "rgba(96, 76, 54, 0.20)");
      farG.addColorStop(1.0, "rgba(168, 132, 74, 0.04)");
      ctx.fillStyle = farG;
      ctx.beginPath();
      ctx.moveTo(w * 0.05, h + 4);
      ctx.lineTo(w * 0.09, h * 0.56);
      ctx.lineTo(w * 0.15, h * 0.48);
      ctx.lineTo(w * 0.21, h * 0.57);
      ctx.lineTo(w * 0.25, h + 4);
      ctx.closePath();
      ctx.fill();

      ctx.beginPath();
      ctx.moveTo(w * 0.48, h + 4);
      ctx.lineTo(w * 0.53, h * 0.42);
      ctx.lineTo(w * 0.58, h * 0.36);
      ctx.lineTo(w * 0.63, h * 0.46);
      ctx.lineTo(w * 0.67, h + 4);
      ctx.closePath();
      ctx.fill();

      /* Sương thung lũng tầng sau (luồn giữa vách đá xa và trung cảnh) */
      drawMistyFogBand(
        ctx, w, h * 0.64, 7, 5.8,
        "rgba(252, 224, 156, 0.14)",
        "rgba(208, 166, 92, 0.04)",
        t
      );

      /* Tầng 2 (trung cảnh): Vách đá Tuyệt Vân Gián bên phải-giữa đặt Đình Cổ + Đèn Lồng */
      var midX = w * 0.69;
      var midTop = h * 0.47;
      var midG = ctx.createLinearGradient(midX, midTop, midX, h);
      midG.addColorStop(0.0, "rgba(56, 44, 38, 0.64)");
      midG.addColorStop(0.62, "rgba(68, 53, 42, 0.44)");
      midG.addColorStop(1.0, "rgba(156, 120, 68, 0.10)");
      ctx.fillStyle = midG;
      ctx.beginPath();
      ctx.moveTo(midX - 38, h + 4);
      ctx.lineTo(midX - 30, h * 0.66);
      ctx.lineTo(midX - 24, midTop + 4);
      ctx.lineTo(midX - 10, midTop);
      ctx.lineTo(midX + 14, midTop + 1);
      ctx.lineTo(midX + 26, h * 0.62);
      ctx.lineTo(midX + 36, h + 4);
      ctx.closePath();
      ctx.fill();

      /* Mạch địa mạch vàng mảnh thở dịu trên sườn đá trung cảnh */
      ctx.save();
      ctx.strokeStyle = "rgba(250, 214, 118, " + (0.24 + pulse * 0.24).toFixed(3) + ")";
      ctx.lineWidth = 1.1;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(midX - 8, midTop + 4);
      ctx.lineTo(midX - 12, midTop + 18);
      ctx.lineTo(midX - 6, midTop + 31);
      ctx.moveTo(midX - 12, midTop + 18);
      ctx.lineTo(midX - 19, midTop + 25);
      ctx.stroke();
      ctx.restore();

      /* Đình cổ Liyue 2 mái cong + đèn lồng ấm treo dưới mái */
      var px = midX + 1, py = midTop;
      ctx.save();
      ctx.fillStyle = "rgba(46, 35, 32, 0.78)";
      ctx.strokeStyle = "rgba(46, 35, 32, 0.82)";
      ctx.fillRect(px - 8, py - 10, 1.8, 11);
      ctx.fillRect(px + 6.2, py - 10, 1.8, 11);
      ctx.beginPath();
      ctx.moveTo(px - 15, py - 9.5);
      ctx.quadraticCurveTo(px, py - 17.5, px + 15, py - 9.5);
      ctx.quadraticCurveTo(px, py - 12.2, px - 15, py - 9.5);
      ctx.closePath();
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(px - 9.5, py - 14.2);
      ctx.quadraticCurveTo(px, py - 21.0, px + 9.5, py - 14.2);
      ctx.closePath();
      ctx.fill();

      /* Đèn lồng vàng ấm dưới mái đình */
      var lanY = py - 6.5;
      var lanG = ctx.createRadialGradient(px, lanY, 0.6, px, lanY, 10 + pulse * 2.5);
      lanG.addColorStop(0.0, "rgba(255, 246, 192, 0.92)");
      lanG.addColorStop(0.45, "rgba(255, 198, 92, 0.42)");
      lanG.addColorStop(1.0, "rgba(255, 180, 72, 0)");
      ctx.fillStyle = lanG;
      ctx.beginPath();
      ctx.arc(px, lanY, 12.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#fff5c4";
      ctx.beginPath();
      ctx.arc(px, lanY, 1.6, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      drawCliffPine(midX - 18, midTop + 3, 0.85, 0.70);

      /* Tầng 3 (cận cảnh bên trái-giữa): mỏm đá thấp cân bố cục & né sạch nút trên phải */
      var nearX = w * 0.27;
      var nearTop = h * 0.60;
      var nearG = ctx.createLinearGradient(nearX, nearTop, nearX, h);
      nearG.addColorStop(0.0, "rgba(48, 38, 34, 0.66)");
      nearG.addColorStop(0.65, "rgba(62, 48, 39, 0.42)");
      nearG.addColorStop(1.0, "rgba(148, 114, 66, 0.08)");
      ctx.fillStyle = nearG;
      ctx.beginPath();
      ctx.moveTo(nearX - 34, h + 4);
      ctx.lineTo(nearX - 24, h * 0.72);
      ctx.lineTo(nearX - 13, nearTop + 3);
      ctx.lineTo(nearX + 4, nearTop);
      ctx.lineTo(nearX + 16, h * 0.70);
      ctx.lineTo(nearX + 26, h + 4);
      ctx.closePath();
      ctx.fill();

      /* Viền ánh trăng vàng mảnh trên sống đá cận cảnh */
      ctx.strokeStyle = "rgba(255, 232, 168, 0.26)";
      ctx.lineWidth = 1.0;
      ctx.beginPath();
      ctx.moveTo(nearX - 13, nearTop + 3);
      ctx.lineTo(nearX + 4, nearTop);
      ctx.lineTo(nearX + 16, h * 0.70);
      ctx.stroke();

      drawCliffPine(nearX - 5, nearTop + 2, 0.92, 0.74);

      /* Sương mây vàng-ngà tầng trước trôi chậm ôm sát chân núi */
      drawMistyFogBand(
        ctx, w, h * 0.79, 8, 9.2,
        "rgba(255, 236, 184, 0.16)",
        "rgba(222, 182, 108, 0.05)",
        t + 4.2
      );

      /* 5 hạt bụi kim sa nhỏ bay bổng trong thung lũng */
      for (var d = 0; d < 5; d++) {
        var dp = (t * 0.15 + d * 0.21) % 1;
        var dx = w * (0.18 + d * 0.16) + Math.sin(t * 1.3 + d * 2.1) * 7;
        var dy = h * 0.84 - dp * h * 0.62;
        var da = Math.sin(dp * Math.PI) * 0.76;
        ctx.fillStyle = "rgba(255, 238, 168, " + da.toFixed(3) + ")";
        ctx.beginPath();
        ctx.moveTo(dx, dy - 3.0);
        ctx.lineTo(dx + 2.0, dy);
        ctx.lineTo(dx, dy + 3.0);
        ctx.lineTo(dx - 2.0, dy);
        ctx.closePath();
        ctx.fill();
      }
    },

    drawAmbient: function (ctx, w, h, topClip, t, list) {
      for (var i = 0; i < list.length; i++) {
        var p = list[i];
        var prog = (p.y - t * p.spd * 0.70) % 1;
        if (prog < 0) prog += 1;
        var y = topClip + prog * (h - topClip);
        var x = ((p.x + Math.sin(t * 0.75 + p.phase) * 0.028 + t * p.drift * 0.5) % 1 + 1) % 1 * w;
        var tw = 0.55 + 0.45 * Math.sin(t * 2.1 + p.phase);
        var a = p.alpha * tw * Math.min(1, prog * 5, (1 - prog) * 5);

        if (i % 3 === 0) {
          /* Mảnh kim sa hình thoi mảnh */
          var s = p.r * 1.1;
          ctx.fillStyle = "rgba(255, 228, 146, " + (a * 0.92).toFixed(3) + ")";
          ctx.beginPath();
          ctx.moveTo(x, y - s * 1.25);
          ctx.lineTo(x + s * 0.78, y);
          ctx.lineTo(x, y + s * 1.25);
          ctx.lineTo(x - s * 0.78, y);
          ctx.closePath();
          ctx.fill();
        } else {
          /* Bụi vàng địa mạch phát sáng dịu */
          var g = ctx.createRadialGradient(x, y, 0.3, x, y, p.r * 2.2);
          g.addColorStop(0.0, "rgba(255, 246, 198, " + a.toFixed(3) + ")");
          g.addColorStop(0.5, "rgba(245, 200, 102, " + (a * 0.52).toFixed(3) + ")");
          g.addColorStop(1.0, "rgba(220, 165, 68, 0)");
          ctx.fillStyle = g;
          ctx.beginPath();
          ctx.arc(x, y, p.r * 2.2, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
  });

  /* --- 5. THẢO (3 PHONG CÁCH: VANARANA → RỪNG NẤM → MƯA SƯƠNG NGỌC) --- */
  /* 5.1. Vanarana (mặc định) */
  var dendroVanarana = {
    drawHeader: function (ctx, w, h, t) {
      /* 3 luồng nắng xiên qua tán */
      for (var r = 0; r < 3; r++) {
        var rx = w * (0.18 + r * 0.24) + Math.sin(t * 0.55 + r * 1.6) * 8;
        var rayG = ctx.createLinearGradient(rx, 0, rx + 30, h);
        rayG.addColorStop(0.0, "rgba(220, 255, 168, 0.16)");
        rayG.addColorStop(0.6, "rgba(138, 224, 146, 0.06)");
        rayG.addColorStop(1.0, "rgba(90, 178, 118, 0)");
        ctx.fillStyle = rayG;
        ctx.beginPath();
        ctx.moveTo(rx - 10, 0);
        ctx.lineTo(rx + 18, 0);
        ctx.lineTo(rx + 56, h);
        ctx.lineTo(rx + 14, h);
        ctx.closePath();
        ctx.fill();
      }

      /* 2 tầng đồi rừng sương ngọc */
      var hill1 = ctx.createLinearGradient(0, h * 0.48, 0, h);
      hill1.addColorStop(0, "rgba(32, 74, 58, 0.42)");
      hill1.addColorStop(1, "rgba(62, 130, 94, 0.08)");
      ctx.fillStyle = hill1;
      ctx.beginPath();
      ctx.moveTo(-10, h + 4);
      ctx.quadraticCurveTo(w * 0.22, h * 0.52, w * 0.50, h * 0.72);
      ctx.quadraticCurveTo(w * 0.78, h * 0.54, w + 10, h * 0.70);
      ctx.lineTo(w + 10, h + 4);
      ctx.closePath();
      ctx.fill();

      var hill2 = ctx.createLinearGradient(0, h * 0.58, 0, h);
      hill2.addColorStop(0, "rgba(24, 58, 46, 0.52)");
      hill2.addColorStop(1, "rgba(52, 110, 82, 0.12)");
      ctx.fillStyle = hill2;
      ctx.beginPath();
      ctx.moveTo(-10, h + 4);
      ctx.quadraticCurveTo(w * 0.34, h * 0.62, w * 0.64, h * 0.78);
      ctx.quadraticCurveTo(w * 0.86, h * 0.66, w + 10, h * 0.78);
      ctx.lineTo(w + 10, h + 4);
      ctx.closePath();
      ctx.fill();

      /* Cành cổ thụ rủ 5 dây liễu nụ sương phát sáng ở khoảng trống giữa-phải */
      ctx.save();
      ctx.strokeStyle = "rgba(36, 76, 56, 0.58)";
      ctx.lineWidth = 2.1;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(w * 0.78, -2);
      ctx.quadraticCurveTo(w * 0.64, 14, w * 0.44, 9);
      ctx.stroke();

      var vines = [
        [w * 0.47, 10, 26, 0.2], [w * 0.53, 12, 34, 1.1],
        [w * 0.59, 13, 28, 2.0], [w * 0.65, 11, 36, 2.9], [w * 0.71, 8, 24, 3.7]
      ];
      for (var v = 0; v < vines.length; v++) {
        var vn = vines[v];
        var sw = Math.sin(t * 1.45 + vn[3]) * 3.8;
        ctx.strokeStyle = "rgba(154, 232, 152, 0.38)";
        ctx.lineWidth = 1.05;
        ctx.beginPath();
        ctx.moveTo(vn[0], vn[1]);
        ctx.quadraticCurveTo(vn[0] + sw * 0.45, vn[1] + vn[2] * 0.52, vn[0] + sw, vn[1] + vn[2]);
        ctx.stroke();

        var bx = vn[0] + sw, by = vn[1] + vn[2];
        var bg = ctx.createRadialGradient(bx, by, 0.4, bx, by, 6.2);
        bg.addColorStop(0, "rgba(242, 255, 184, 0.90)");
        bg.addColorStop(0.55, "rgba(152, 240, 128, 0.36)");
        bg.addColorStop(1, "rgba(152, 240, 128, 0)");
        ctx.fillStyle = bg;
        ctx.beginPath();
        ctx.arc(bx, by, 6.2, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();

      /* 3 đóa sen phát quang ven mặt nước */
      var lotuses = [[w * 0.25, h * 0.80, 1.0], [w * 0.48, h * 0.83, 0.84], [w * 0.68, h * 0.81, 0.92]];
      for (var l = 0; l < lotuses.length; l++) {
        var lt = lotuses[l];
        var bob = Math.sin(t * 1.7 + l * 1.8) * 1.1;
        var lx = lt[0], ly = lt[1] + bob, ls = lt[2];
        var lg = ctx.createRadialGradient(lx, ly - 1, 0.5, lx, ly - 1, 12 * ls);
        lg.addColorStop(0, "rgba(232, 255, 178, 0.55)");
        lg.addColorStop(1, "rgba(130, 232, 146, 0)");
        ctx.fillStyle = lg;
        ctx.beginPath();
        ctx.arc(lx, ly - 1, 12 * ls, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = "rgba(198, 252, 168, 0.72)";
        ctx.beginPath();
        ctx.ellipse(lx - 3.6 * ls, ly, 3.8 * ls, 1.7 * ls, -0.25, 0, Math.PI * 2);
        ctx.ellipse(lx + 3.6 * ls, ly, 3.8 * ls, 1.7 * ls, 0.25, 0, Math.PI * 2);
        ctx.ellipse(lx, ly - 1.6 * ls, 2.2 * ls, 3.2 * ls, 0, 0, Math.PI * 2);
        ctx.fill();
      }

      drawMistyFogBand(ctx, w, h * 0.77, 6, 7.2, "rgba(182, 246, 188, 0.12)", "rgba(104, 198, 138, 0.04)", t);
    },
    drawAmbient: function (ctx, w, h, topClip, t, list) {
      drawDendroSpores(ctx, w, h, topClip, t, list, "rgba(242,255,186,A)", "rgba(154,238,128,A)");
    }
  };
  register("element_dendro", dendroVanarana);
  register("element_dendro:vanarana", dendroVanarana);

  /* 5.2. Rừng Nấm Mawtiyima */
  register("element_dendro:mawtiyima", {
    drawHeader: function (ctx, w, h, t) {
      var pulse = 0.55 + 0.45 * Math.sin(t * 1.5);
      var shrooms = [
        { x: w * 0.30, y: h * 0.86, stemH: 26, capRx: 26, capRy: 11, ph: 0.2 },
        { x: w * 0.56, y: h * 0.88, stemH: 38, capRx: 36, capRy: 14, ph: 1.5 },
        { x: w * 0.76, y: h * 0.86, stemH: 22, capRx: 22, capRy: 9.5, ph: 2.8 }
      ];

      for (var i = 0; i < shrooms.length; i++) {
        var s = shrooms[i];
        var p = 0.6 + 0.4 * Math.sin(t * 1.7 + s.ph);
        var capY = s.y - s.stemH;

        /* Hào quang dưới tán nấm */
        var glow = ctx.createRadialGradient(s.x, capY + 5, 2, s.x, capY + 5, s.capRx * 1.45);
        glow.addColorStop(0.0, "rgba(164, 255, 212, " + (0.34 * p).toFixed(3) + ")");
        glow.addColorStop(0.55, "rgba(86, 206, 172, " + (0.14 * p).toFixed(3) + ")");
        glow.addColorStop(1.0, "rgba(52, 146, 130, 0)");
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(s.x, capY + 5, s.capRx * 1.45, 0, Math.PI * 2);
        ctx.fill();

        /* Thân nấm cong mềm */
        ctx.strokeStyle = "rgba(42, 92, 86, 0.66)";
        ctx.lineWidth = s.capRx * 0.16;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(s.x, s.y + 4);
        ctx.quadraticCurveTo(s.x - 3, s.y - s.stemH * 0.5, s.x, capY + 2);
        ctx.stroke();

        /* Mặt dưới tán phát sáng */
        ctx.fillStyle = "rgba(186, 255, 216, " + (0.36 + 0.18 * p).toFixed(3) + ")";
        ctx.beginPath();
        ctx.ellipse(s.x, capY + 2.5, s.capRx * 0.86, s.capRy * 0.42, 0, 0, Math.PI * 2);
        ctx.fill();

        /* Mũ nấm bán trong suốt */
        var capG = ctx.createLinearGradient(s.x, capY - s.capRy, s.x, capY + 4);
        capG.addColorStop(0.0, "rgba(74, 168, 146, 0.72)");
        capG.addColorStop(0.65, "rgba(40, 102, 96, 0.68)");
        capG.addColorStop(1.0, "rgba(126, 232, 194, 0.48)");
        ctx.fillStyle = capG;
        ctx.beginPath();
        ctx.ellipse(s.x, capY + 2, s.capRx, s.capRy, 0, Math.PI, 0);
        ctx.quadraticCurveTo(s.x, capY + 6, s.x - s.capRx, capY + 2);
        ctx.closePath();
        ctx.fill();

        /* Chấm sáng trên mũ nấm */
        ctx.fillStyle = "rgba(232, 255, 224, " + (0.55 * p).toFixed(3) + ")";
        ctx.beginPath();
        ctx.arc(s.x - s.capRx * 0.35, capY - s.capRy * 0.36, 2.0, 0, Math.PI * 2);
        ctx.arc(s.x + s.capRx * 0.22, capY - s.capRy * 0.52, 2.4, 0, Math.PI * 2);
        ctx.arc(s.x + s.capRx * 0.50, capY - s.capRy * 0.20, 1.6, 0, Math.PI * 2);
        ctx.fill();
      }

      /* Bào tử phát quang bay lên từ các tán nấm */
      for (var k = 0; k < 10; k++) {
        var bp = (t * 0.16 + k * 0.11) % 1;
        var bx = w * (0.20 + k * 0.068) + Math.sin(t * 1.8 + k * 1.9) * 8;
        var by = h * 0.80 - bp * h * 0.64;
        var ba = Math.sin(bp * Math.PI) * (0.55 + pulse * 0.3);
        ctx.fillStyle = k % 2 === 0
          ? "rgba(224, 255, 186, " + ba.toFixed(3) + ")"
          : "rgba(148, 248, 214, " + ba.toFixed(3) + ")";
        ctx.beginPath();
        ctx.arc(bx, by, 1.5 + (k % 3) * 0.5, 0, Math.PI * 2);
        ctx.fill();
      }

      drawMistyFogBand(ctx, w, h * 0.80, 6, 7.6, "rgba(154, 244, 214, 0.13)", "rgba(82, 182, 168, 0.04)", t);
    },
    drawAmbient: function (ctx, w, h, topClip, t, list) {
      drawDendroSpores(ctx, w, h, topClip, t, list, "rgba(218,255,226,A)", "rgba(114,238,194,A)");
    }
  });

  /* 5.3. Mưa Sương Ngọc · Mưa Mảnh Xiên + Vòng Gợn Phát Sáng + Sương Ngọc */
  register("element_dendro:jade_rain", {
    drawHeader: function (ctx, w, h, t) {
      /* Quầng sáng trăng sương dịu phía trên giữa-trái */
      var mx = w * 0.36, my = h * 0.22;
      var moonGlow = ctx.createRadialGradient(mx, my, 4, mx, my, 96);
      moonGlow.addColorStop(0.0, "rgba(220, 255, 246, 0.28)");
      moonGlow.addColorStop(0.48, "rgba(128, 232, 214, 0.12)");
      moonGlow.addColorStop(1.0, "rgba(74, 163, 154, 0)");
      ctx.fillStyle = moonGlow;
      ctx.beginPath();
      ctx.arc(mx, my, 96, 0, Math.PI * 2);
      ctx.fill();

      /* Dải đồi sương xa cực nhẹ tạo độ sâu */
      var hillG = ctx.createLinearGradient(0, h * 0.56, 0, h);
      hillG.addColorStop(0.0, "rgba(38, 96, 94, 0.30)");
      hillG.addColorStop(1.0, "rgba(86, 174, 162, 0.05)");
      ctx.fillStyle = hillG;
      ctx.beginPath();
      ctx.moveTo(-10, h + 4);
      ctx.quadraticCurveTo(w * 0.24, h * 0.64, w * 0.54, h * 0.74);
      ctx.quadraticCurveTo(w * 0.80, h * 0.60, w + 10, h * 0.72);
      ctx.lineTo(w + 10, h + 4);
      ctx.closePath();
      ctx.fill();

      /* Vài thân trúc mảnh mờ sương ở 2 rìa (giữ giữa header hoàn toàn thoáng) */
      ctx.save();
      ctx.lineCap = "round";
      var stalks = [
        [w * 0.09, h * 0.22, -4, 0.24],
        [w * 0.13, h * 0.34,  3, 0.18],
        [w * 0.86, h * 0.26, -3, 0.20],
        [w * 0.90, h * 0.38,  4, 0.16]
      ];
      for (var s = 0; s < stalks.length; s++) {
        var st = stalks[s];
        var sway = Math.sin(t * 1.15 + s * 1.6) * 2.4;
        ctx.strokeStyle = "rgba(182, 248, 234, " + st[3].toFixed(2) + ")";
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(st[0], h + 2);
        ctx.quadraticCurveTo(st[0] + st[2] * 0.4 + sway * 0.5, (h + st[1]) * 0.5, st[0] + st[2] + sway, st[1]);
        ctx.stroke();
      }
      ctx.restore();

      /* 18 tia mưa sương mảnh rơi xiên mượt */
      ctx.save();
      ctx.lineCap = "round";
      for (var r = 0; r < 18; r++) {
        var speed = 0.52 + (r % 4) * 0.14;
        var rp = (t * speed + r * 0.137) % 1;
        var baseX = ((r * 31.7 + 18) % (w + 40)) - 20;
        var rx = baseX - rp * 22;
        var ry = -12 + rp * (h * 0.96);
        var len = 10 + (r % 3) * 4.5;
        var ra = Math.sin(rp * Math.PI) * (0.34 + (r % 3) * 0.12);

        var rg = ctx.createLinearGradient(rx + len * 0.26, ry - len, rx, ry);
        rg.addColorStop(0.0, "rgba(218, 255, 246, 0)");
        rg.addColorStop(1.0, "rgba(218, 255, 246, " + ra.toFixed(3) + ")");
        ctx.strokeStyle = rg;
        ctx.lineWidth = r % 3 === 0 ? 1.25 : 0.95;
        ctx.beginPath();
        ctx.moveTo(rx + len * 0.26, ry - len);
        ctx.lineTo(rx, ry);
        ctx.stroke();
      }
      ctx.restore();

      /* 5 vòng gợn phát sáng lan ra nơi giọt mưa chạm mặt nước */
      var ripples = [
        [w * 0.20, h * 0.81, 0.00],
        [w * 0.37, h * 0.84, 0.23],
        [w * 0.52, h * 0.80, 0.47],
        [w * 0.67, h * 0.85, 0.69],
        [w * 0.80, h * 0.82, 0.86]
      ];
      for (var k = 0; k < ripples.length; k++) {
        var rp2 = (t * 0.48 + ripples[k][2]) % 1;
        var radX = 3 + rp2 * 16;
        var radY = 1.2 + rp2 * 4.2;
        var alpha = (1 - rp2) * (1 - rp2) * 0.56;
        ctx.strokeStyle = "rgba(202, 255, 242, " + alpha.toFixed(3) + ")";
        ctx.lineWidth = 1.05;
        ctx.beginPath();
        ctx.ellipse(ripples[k][0], ripples[k][1], radX, radY, 0, 0, Math.PI * 2);
        ctx.stroke();
      }

      /* Lớp sương ngọc mỏng bay sát mặt nước */
      drawMistyFogBand(ctx, w, h * 0.80, 7, 7.0, "rgba(186, 252, 240, 0.14)", "rgba(96, 204, 192, 0.04)", t);
    },
    drawAmbient: function (ctx, w, h, topClip, t, list) {
      ctx.save();
      ctx.lineCap = "round";
      for (var i = 0; i < list.length; i++) {
        var p = list[i];
        var prog = (p.y + t * p.spd * 1.15) % 1;
        var y = topClip + prog * (h - topClip);
        var x = ((p.x - t * 0.022 + Math.sin(t * 0.7 + p.phase) * 0.015) % 1 + 1) % 1 * w;
        var a = p.alpha * Math.min(1, prog * 5, (1 - prog) * 5);

        if (i % 2 === 0) {
          ctx.strokeStyle = "rgba(204, 255, 244, " + (a * 0.85).toFixed(3) + ")";
          ctx.lineWidth = 1.0;
          ctx.beginPath();
          ctx.moveTo(x + 2.4, y - 8.5);
          ctx.lineTo(x, y);
          ctx.stroke();
        } else {
          var g = ctx.createRadialGradient(x, y, 0.3, x, y, p.r * 2.1);
          g.addColorStop(0.0, "rgba(232, 255, 248, " + a.toFixed(3) + ")");
          g.addColorStop(0.55, "rgba(138, 242, 220, " + (a * 0.45).toFixed(3) + ")");
          g.addColorStop(1.0, "rgba(96, 204, 192, 0)");
          ctx.fillStyle = g;
          ctx.beginPath();
          ctx.arc(x, y, p.r * 2.1, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      ctx.restore();
    }
  });

  /* ==================== VÒNG LẶP 60FPS CÓ ĐIỀU KIỆN (0% CPU KHI TẮT) ==================== */
  function currentScene() {
    var id = root.getAttribute("data-theme") || "firefly";
    var variant = root.getAttribute("data-theme-variant") || "";
    if (variant && _scenes[id + ":" + variant]) {
      return _scenes[id + ":" + variant];
    }
    return _scenes[id] || null;
  }

  function isActive() {
    if (document.hidden || document.body.classList.contains("fx-paused")) return false;
    return !!currentScene();
  }

  function syncSizes() {
    var dpr = Math.min(global.devicePixelRatio || 1, 2);

    var cw = Math.max(300, Math.round(heroHeader.clientWidth || 430));
    var ch = Math.max(60, Math.round(heroHeader.clientHeight || 104));
    if (hdrCanvas.width !== Math.round(cw * dpr) || hdrCanvas.height !== Math.round(ch * dpr)) {
      hW = cw; hH = ch;
      hdrCanvas.width = Math.round(cw * dpr);
      hdrCanvas.height = Math.round(ch * dpr);
      hCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    var sw = Math.max(300, Math.round(shell.clientWidth || 430));
    var sh = Math.max(180, Math.round(shell.clientHeight || 525));
    if (ambCanvas.width !== Math.round(sw * dpr) || ambCanvas.height !== Math.round(sh * dpr)) {
      aW = sw; aH = sh;
      ambCanvas.width = Math.round(sw * dpr);
      ambCanvas.height = Math.round(sh * dpr);
      aCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
  }

  function clearBoth() {
    hCtx.clearRect(0, 0, hW, hH);
    aCtx.clearRect(0, 0, aW, aH);
  }

  function tick(ts) {
    if (!isActive()) {
      stopLoop();
      clearBoth();
      return;
    }
    syncSizes();
    if (!lastTs) lastTs = ts;
    var dt = Math.min(0.05, Math.max(0.001, (ts - lastTs) / 1000));
    lastTs = ts;
    tSec += dt;

    var scene = currentScene();
    hCtx.clearRect(0, 0, hW, hH);
    aCtx.clearRect(0, 0, aW, aH);

    if (scene) {
      if (typeof scene.drawHeader === "function") {
        scene.drawHeader(hCtx, hW, hH, tSec);
      }
      if (typeof scene.drawAmbient === "function") {
        var topClip = Math.min(aH - 20, Math.max(76, hH + 4));
        scene.drawAmbient(aCtx, aW, aH, topClip, tSec, particles);
      }
    }
    rafId = requestAnimationFrame(tick);
  }

  function startLoop() {
    if (rafId !== null || !isActive()) return;
    hdrCanvas.style.display = "block";
    ambCanvas.style.display = "block";
    syncSizes();
    lastTs = 0;
    rafId = requestAnimationFrame(tick);
  }

  function stopLoop() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    if (!currentScene()) {
      hdrCanvas.style.display = "none";
      ambCanvas.style.display = "none";
    }
  }

  function syncLoopState() {
    if (isActive()) startLoop();
    else { stopLoop(); clearBoth(); }
  }

  if (typeof MutationObserver !== "undefined") {
    new MutationObserver(syncLoopState).observe(root, {
      attributes: true,
      attributeFilter: ["data-theme", "data-theme-variant"]
    });
    new MutationObserver(syncLoopState).observe(document.body, {
      attributes: true,
      attributeFilter: ["class"]
    });
  }
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(function () {
      syncSizes();
      syncLoopState();
    }).observe(shell);
  }
  document.addEventListener("visibilitychange", syncLoopState);

  /* Expose Registry cho đợt mở rộng sau (Băng, Phong) */
  global.ElementalSceneRegistry = {
    register: register,
    has: function (id) { return !!_scenes[id]; }
  };

  syncLoopState();
})(window);