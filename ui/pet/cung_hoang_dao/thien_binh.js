(function (global) {
  "use strict";
  var Reg = global.MascotRegistry;
  var P = global.MascotPrimitives;
  if (!Reg || !P) return;

  Reg.registerPalette("zodiac_libra", {
    core: "#fffaf0",
    mid: "#ffd588",
    deep: "#9f84f2",
    accent: "#fff1a8",
    patch: "#4b3878",
    blush: "rgba(255, 152, 186, 0.54)",
    eye: "#35265c",
    glow: "rgba(255, 214, 138, 0.44)",
    spark: ["#fff5c4", "#ffd480", "#d8c4ff"]
  });

  Reg.register({
    id: "zodiac_libra",
    name: "Tiểu Tiên Cân Sao",
    tag: "Thiên Bình · ♎",
    group: "zodiac",
    originTheme: "zodiac_libra",
    fxType: "celestial_balance",
    motionProfile: "pendulum_scale",
    avatarView: { cx: 32, cy: 33, sc: 0.70, yaw: 0.15 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.55;
      var t = st.timeSec;
      var op = st.opacity;
      var isSleep = expr === "sleep";

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, isSleep ? 34 : 44, pal.glow);

      /* Đôi cánh thiên thần bán trong suốt */
      var flap = isSleep ? -0.45 : Math.sin(t * (expr === "happy" ? 10.0 : 4.8)) * 0.24;
      for (var s = -1; s <= 1; s += 2) {
        ctx.save();
        ctx.translate(s * 9.5 - py * 1.8, 2.0);
        ctx.rotate(s * (isSleep ? 0.26 : 0.68 + flap));
        var wg = ctx.createLinearGradient(0, -14, s * 14, 10);
        wg.addColorStop(0, "#ffffff");
        wg.addColorStop(0.55, pal.mid);
        wg.addColorStop(1, "rgba(159, 132, 242, 0.20)");
        ctx.fillStyle = wg;
        ctx.globalAlpha = op * 0.84;
        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.bezierCurveTo(s * 14, -12, s * 22, -2, s * 15, 7);
        ctx.bezierCurveTo(s * 10, 12, s * 4, 8, 0, 4);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }
      ctx.globalAlpha = op;

      /* Áo choàng tinh tú mềm */
      var cloakSway = isSleep ? 0 : Math.sin(t * 3.6) * 2.0;
      var ckG = ctx.createLinearGradient(0, 2, 0, 22);
      ckG.addColorStop(0, pal.deep);
      ckG.addColorStop(0.6, pal.patch);
      ckG.addColorStop(1, "rgba(75, 56, 120, 0.18)");
      ctx.fillStyle = ckG;
      ctx.beginPath();
      ctx.moveTo(-11.5, 4);
      ctx.quadraticCurveTo(-15.5 + cloakSway * 0.4, 16, -9.5 + cloakSway, 21.5);
      ctx.quadraticCurveTo(0, 18.5, 9.5 + cloakSway, 21.5);
      ctx.quadraticCurveTo(15.5 + cloakSway * 0.4, 16, 11.5, 4);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = pal.accent;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(-9.5, 5.5);
      ctx.quadraticCurveTo(0, 9.5, 9.5, 5.5);
      ctx.stroke();

      /* Đầu chibi & vòng hào quang công lý */
      ctx.save();
      ctx.rotate(st.headTilt * 0.65);

      ctx.strokeStyle = pal.accent;
      ctx.lineWidth = 1.7;
      ctx.globalAlpha = op * (isSleep ? 0.65 : 0.92);
      ctx.beginPath();
      ctx.ellipse(py * 1.5, -18.5, 9.5, 2.8, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.globalAlpha = op;

      var headG = ctx.createRadialGradient(-2 + py * 3.2, -9, 2, 0, -4, 16.5);
      headG.addColorStop(0, "#ffffff");
      headG.addColorStop(0.68, pal.core);
      headG.addColorStop(1, pal.mid);
      ctx.fillStyle = headG;
      ctx.beginPath();
      ctx.ellipse(0, -4.2, 13.8, 12.2, 0, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = pal.mid;
      ctx.beginPath();
      ctx.moveTo(-12.2, -6.8);
      ctx.quadraticCurveTo(-4, -16.8, 2, -14.8);
      ctx.quadraticCurveTo(10, -15.6, 12.2, -6.8);
      ctx.quadraticCurveTo(5, -10.8, 0, -8.8);
      ctx.quadraticCurveTo(-6, -11.0, -12.2, -6.8);
      ctx.closePath();
      ctx.fill();

      P.drawFace25D(ctx, py * 4.2, -3.5, 4.6, 2.6, pal, expr, py, false, op);
      ctx.restore();

      /* Đòn cân công lý nghiêng theo quán tính ngang vx */
      var beamAngle = isSleep
        ? 0
        : Math.max(-0.28, Math.min(0.28, -st.vx * 0.0024 + Math.sin(t * 2.2) * 0.06));
      var halfSpan = 21.5;

      ctx.save();
      ctx.translate(0, 8.2);
      ctx.rotate(beamAngle);

      var barG = ctx.createLinearGradient(-halfSpan, 0, halfSpan, 0);
      barG.addColorStop(0, pal.accent);
      barG.addColorStop(0.5, "#ffffff");
      barG.addColorStop(1, pal.accent);
      ctx.strokeStyle = barG;
      ctx.lineWidth = 2.1;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(-halfSpan, 0);
      ctx.lineTo(halfSpan, 0);
      ctx.stroke();

      ctx.fillStyle = pal.deep;
      ctx.beginPath();
      ctx.arc(0, 0, 2.6, 0, Math.PI * 2);
      ctx.fill();

      function drawPan(px, isSun) {
        ctx.save();
        ctx.translate(px, 0);
        ctx.rotate(-beamAngle);

        ctx.strokeStyle = "rgba(255, 241, 168, 0.72)";
        ctx.lineWidth = 0.9;
        ctx.beginPath();
        ctx.moveTo(0, 0); ctx.lineTo(-5.2, 8.8);
        ctx.moveTo(0, 0); ctx.lineTo(5.2, 8.8);
        ctx.stroke();

        ctx.fillStyle = pal.accent;
        ctx.beginPath();
        ctx.arc(0, 8.8, 6.2, 0, Math.PI);
        ctx.closePath();
        ctx.fill();

        if (isSun) {
          P.drawMiniSun(ctx, 0, 5.2, 3.6, "#ffcf5c", op, t * 0.8);
        } else {
          P.drawCrescent(ctx, 0.4, 5.2, 3.8, "#d4c6ff", op, -0.35);
        }
        ctx.restore();
      }

      drawPan(-halfSpan, true);
      drawPan(halfSpan, false);
      ctx.restore();

      ctx.restore();
    }
  });
})(window);