(function (global) {
  "use strict";
  var Reg = global.MascotRegistry;
  var P = global.MascotPrimitives;
  if (!Reg || !P) return;

  Reg.registerPalette("zodiac_cancer", {
    core: "#f3fbff",
    mid: "#8ee6ff",
    deep: "#8d82f5",
    accent: "#ffeb99",
    patch: "#253e70",
    blush: "rgba(255, 148, 196, 0.58)",
    eye: "#1c2d5c",
    glow: "rgba(139, 232, 255, 0.46)",
    spark: ["#e4f9ff", "#96e8ff", "#d4c2ff", "#ffefab"]
  });

  Reg.THEME_DEFAULT_MASCOT.zodiac_cancer = "zodiac_cancer";

  Reg.register({
    id: "zodiac_cancer",
    name: "Tinh Cung Nguyệt Giải",
    tag: "Cự Giải · ♋",
    group: "zodiac",
    originTheme: "zodiac_cancer",
    fxType: "water_moon",
    motionProfile: "crab_scurry",
    avatarView: { cx: 32, cy: 36, sc: 0.62, yaw: 0.25 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.58;
      var t = st.timeSec;
      var op = st.opacity;
      var isSleep = expr === "sleep";

      ctx.save();
      P.applyLocalTransform(ctx, st);
      ctx.scale(1.22, 1.22);
      P.drawAura(ctx, 0, 0, isSleep ? 32 : 40, pal.glow);

      /* 6 chân cua khớp mảnh */
      ctx.strokeStyle = pal.deep;
      ctx.lineWidth = 2.4;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      for (var side = -1; side <= 1; side += 2) {
        for (var leg = 0; leg < 3; leg++) {
          var phase = t * (expr === "happy" ? 10.5 : 5.2) + leg * 1.15 + (side > 0 ? Math.PI : 0);
          var kick = isSleep ? 0 : Math.sin(phase) * 2.8;
          var baseX = side * (11.5 + leg * 1.9) - py * 1.4;
          var baseY = 5.5 + leg * 2.1;
          var midX = isSleep ? side * (12.8 + leg * 1.2) : baseX + side * (5.2 - leg * 0.4);
          var midY = isSleep ? 11.2 + leg * 0.7 : baseY + 1.4 + kick * 0.55;
          var tipX = isSleep ? side * (9.5 + leg * 1.0) : midX + side * 3.0;
          var tipY = isSleep ? 13.0 + leg * 0.5 : midY + 4.8 + kick;

          ctx.globalAlpha = op * (0.86 - leg * 0.08);
          ctx.beginPath();
          ctx.moveTo(baseX, baseY);
          ctx.lineTo(midX, midY);
          ctx.lineTo(tipX, tipY);
          ctx.stroke();
        }
      }
      ctx.globalAlpha = op;

      /* Thân cua tròn sứ pha ngọc trai */
      var bodyG = ctx.createRadialGradient(-2 + py * 3.2, 2, 2, 0, 5, 16.5);
      bodyG.addColorStop(0, "#ffffff");
      bodyG.addColorStop(0.68, pal.core);
      bodyG.addColorStop(1, pal.mid);
      ctx.fillStyle = bodyG;
      ctx.beginPath();
      ctx.ellipse(0, isSleep ? 6.0 : 5.2, 15.2, 10.2, 0, 0, Math.PI * 2);
      ctx.fill();

      /* Mai vỏ sò xà cừ 5 gân */
      ctx.save();
      ctx.translate(0, isSleep ? 2.2 : 0);
      ctx.rotate(st.headTilt * 0.45);

      var shellG = ctx.createRadialGradient(-4 + py * 3.5, -11, 2, 0, -4, 22);
      shellG.addColorStop(0, "#ffffff");
      shellG.addColorStop(0.42, pal.mid);
      shellG.addColorStop(0.84, pal.deep);
      shellG.addColorStop(1, pal.patch);
      ctx.fillStyle = shellG;
      ctx.beginPath();
      ctx.moveTo(-18.2, 2.2);
      ctx.bezierCurveTo(-19.5, -12.5, -10.5, -18.2, 0, -18.2);
      ctx.bezierCurveTo(10.5, -18.2, 19.5, -12.5, 18.2, 2.2);
      ctx.quadraticCurveTo(11.5, -1.8, 6.0, 0.8);
      ctx.quadraticCurveTo(0, -2.5, -6.0, 0.8);
      ctx.quadraticCurveTo(-11.5, -1.8, -18.2, 2.2);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = "rgba(255, 255, 255, 0.46)";
      ctx.lineWidth = 1.05;
      var ribXs = [-11.5, -5.8, 0, 5.8, 11.5];
      for (var r = 0; r < ribXs.length; r++) {
        ctx.beginPath();
        ctx.moveTo(py * 1.8, -16.8);
        ctx.quadraticCurveTo(ribXs[r] * 0.65 + py * 2.0, -9.5, ribXs[r] + py * 1.4, -0.5);
        ctx.stroke();
      }

      /* Vương miện trăng khuyết vàng trên đỉnh mai */
      P.drawCrescent(ctx, py * 2.2, -16.2, 4.9, pal.accent, op * 0.98, -0.25);

      /* 2 râu cảm biến nhỏ phía trên mắt */
      var antWig = isSleep ? 0 : Math.sin(t * 4.4) * 1.1;
      ctx.strokeStyle = pal.core;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(-4.2 + py * 2.8, -1.8);
      ctx.quadraticCurveTo(-5.8 + py * 2.8, -6.5 + antWig, -7.2 + py * 2.8, -7.4 + antWig);
      ctx.moveTo(4.2 + py * 2.8, -1.8);
      ctx.quadraticCurveTo(5.8 + py * 2.8, -6.5 - antWig, 7.2 + py * 2.8, -7.4 - antWig);
      ctx.stroke();
      ctx.restore();

      P.drawFace25D(ctx, py * 4.2, isSleep ? 5.6 : 4.8, 4.9, 2.7, pal, expr, py, false, op);

      function drawClaw(cx, cy, rot, sc, flipX) {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(rot);
        ctx.scale(flipX * sc, sc);
        var clG = ctx.createRadialGradient(-2, -2, 1, 0, 0, 8.5);
        clG.addColorStop(0, "#ffffff");
        clG.addColorStop(0.55, pal.mid);
        clG.addColorStop(1, pal.deep);
        ctx.fillStyle = clG;
        ctx.beginPath();
        ctx.arc(0, 0, 6.2, 0.35, Math.PI * 1.85);
        ctx.lineTo(1.2, 0.2);
        ctx.closePath();
        ctx.fill();
        ctx.fillStyle = "rgba(255,255,255,0.68)";
        ctx.beginPath();
        ctx.ellipse(-2.0, -2.4, 2.1, 1.1, -0.45, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }

      if (isSleep) {
        drawClaw(-7.2 + py * 2.0, 10.6, 0.38, 0.92, 1);
        drawClaw(7.2 + py * 2.0, 10.6, -0.38, 0.92, -1);

        var glowPulse = 0.85 + Math.sin(t * 2.2) * 0.15;
        P.drawAura(ctx, py * 2.2, -4.5, 11 * glowPulse, "rgba(255, 240, 185, 0.42)");
        var pSleepG = ctx.createRadialGradient(py * 2.2 - 1.2, -5.8, 0.6, py * 2.2, -4.5, 4.2);
        pSleepG.addColorStop(0, "#ffffff");
        pSleepG.addColorStop(0.55, pal.accent);
        pSleepG.addColorStop(1, pal.mid);
        ctx.fillStyle = pSleepG;
        ctx.beginPath();
        ctx.arc(py * 2.2, -4.5, 4.0, 0, Math.PI * 2);
        ctx.fill();
      } else {
        var waveL = Math.sin(t * 4.2) * 0.12;
        var waveR = Math.sin(t * 3.6 + 1.0) * 0.10;
        drawClaw(-14.6 + py * 1.6, 8.2, 0.48 + waveL, 0.95, 1);

        var rClawX = 16.0 + py * 1.4;
        var rClawY = -3.8 + Math.sin(t * 3.2) * 1.4;
        drawClaw(rClawX, rClawY, -0.78 + waveR, 1.04, -1);

        /* Viên ngọc trai phát sáng có vòng hành tinh */
        var orbX = rClawX + 1.5;
        var orbY = rClawY - 10.5 + Math.sin(t * 4.0) * 1.2;
        P.drawAura(ctx, orbX, orbY, 12.5, "rgba(182, 244, 255, 0.55)");

        ctx.save();
        ctx.translate(orbX, orbY);
        ctx.rotate(-0.32 + Math.sin(t * 2.0) * 0.12);
        ctx.strokeStyle = pal.accent;
        ctx.globalAlpha = op * 0.72;
        ctx.lineWidth = 1.1;
        ctx.beginPath();
        ctx.ellipse(0, 0, 8.8, 2.7, 0, Math.PI, Math.PI * 2);
        ctx.stroke();
        ctx.restore();

        var pearlG = ctx.createRadialGradient(orbX - 1.8, orbY - 1.8, 0.8, orbX, orbY, 5.2);
        pearlG.addColorStop(0, "#ffffff");
        pearlG.addColorStop(0.5, pal.core);
        pearlG.addColorStop(0.85, pal.mid);
        pearlG.addColorStop(1, pal.deep);
        ctx.fillStyle = pearlG;
        ctx.beginPath();
        ctx.arc(orbX, orbY, 5.0, 0, Math.PI * 2);
        ctx.fill();

        ctx.save();
        ctx.translate(orbX, orbY);
        ctx.rotate(-0.32 + Math.sin(t * 2.0) * 0.12);
        ctx.strokeStyle = "#ffffff";
        ctx.globalAlpha = op * 0.85;
        ctx.lineWidth = 1.15;
        ctx.beginPath();
        ctx.ellipse(0, 0, 8.8, 2.7, 0, 0, Math.PI);
        ctx.stroke();
        ctx.restore();
      }

      ctx.restore();
    }
  });
})(window);