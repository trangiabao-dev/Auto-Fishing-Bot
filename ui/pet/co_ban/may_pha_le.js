(function (global) {
  "use strict";
  var Reg = global.MascotRegistry;
  var P = global.MascotPrimitives;
  if (!Reg || !P) return;

  /* CRYSTAL CLOUD — Tinh Linh Mây Pha Lê (Không đuôi dây dài) */
  Reg.register({
    id: "crystal_cloud",
    name: "Tinh Linh Mây Pha Lê",
    tag: "Sương Hồng Oải Hương",
    group: "classic",
    originTheme: "lavender_mist",
    fxType: "water_moon",
    avatarView: { cx: 32, cy: 36, sc: 0.84, yaw: 0.16 },
    draw: function (ctx, pal, expr, st) {
      var py = (st.yaw || 0) * 0.58;
      var ay = Math.abs(py);
      var t = st.timeSec || 0;
      var op = st.opacity === undefined ? 1.0 : st.opacity;
      var isSleep = expr === "sleep";

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, isSleep ? 30 : 40, pal.glow);

      /* Đôi cánh pha lê tí hon vỗ nhẹ hai bên (thay thế hoàn toàn đuôi dây) */
      var flapRate = isSleep ? 2.0 : (expr === "happy" ? 11.5 : 5.6);
      var flap = Math.sin(t * flapRate) * (isSleep ? 0.08 : 0.28);
      for (var s = -1; s <= 1; s += 2) {
        var depthScale = 1 - Math.max(0, -s * py) * 0.22;
        ctx.save();
        ctx.translate(s * (15.0 - ay * 1.6) - py * 1.5, -1.5);
        ctx.rotate(s * (0.28 + flap) - py * 0.08);
        ctx.scale(s * depthScale, 1);

        var wg = ctx.createLinearGradient(0, -10, 12, 6);
        wg.addColorStop(0.0, "#ffffff");
        wg.addColorStop(0.45, pal.mid);
        wg.addColorStop(1.0, pal.deep);
        ctx.fillStyle = wg;
        ctx.globalAlpha = op * 0.86;
        ctx.beginPath();
        ctx.moveTo(0, 1);
        ctx.lineTo(7.2, -9.5);
        ctx.lineTo(13.2, -2.2);
        ctx.lineTo(8.5, 4.8);
        ctx.closePath();
        ctx.fill();

        /* Đường cắt mặt pha lê phản quang */
        ctx.strokeStyle = "rgba(255, 255, 255, 0.78)";
        ctx.lineWidth = 0.9;
        ctx.beginPath();
        ctx.moveTo(1.5, 0.2);
        ctx.lineTo(9.8, -3.4);
        ctx.moveTo(7.2, -9.5);
        ctx.lineTo(7.2, 1.8);
        ctx.stroke();
        ctx.restore();
      }
      ctx.globalAlpha = op;

      /* Thân mây ngọc tròn mềm đa lớp */
      ctx.save();
      ctx.rotate((st.headTilt || 0) * 0.65);
      ctx.scale(isSleep ? 1.07 : 1.0, isSleep ? 0.88 : 1.0);

      var cg = ctx.createRadialGradient(-3 + py * 3.5, -8, 2, 0, 2, 23);
      cg.addColorStop(0.0, "#ffffff");
      cg.addColorStop(0.56, pal.core);
      cg.addColorStop(0.86, pal.mid);
      cg.addColorStop(1.0, pal.deep);
      ctx.fillStyle = cg;

      var puffs = [
        [-12.2, 4.2, 8.2],
        [12.2, 4.2, 8.2],
        [-7.5, 8.8, 8.4],
        [7.5, 8.8, 8.4],
        [0, 9.6, 8.8],
        [-9.2, -4.5, 8.8],
        [9.2, -4.5, 8.8],
        [0, -8.2, 9.8],
        [0, 1.0, 13.5]
      ];
      ctx.beginPath();
      for (var i = 0; i < puffs.length; i++) {
        ctx.moveTo(puffs[i][0] + puffs[i][2], puffs[i][1]);
        ctx.arc(puffs[i][0], puffs[i][1], puffs[i][2], 0, Math.PI * 2);
      }
      ctx.fill();

      /* Ánh bóng ngọc trai đỉnh mây */
      ctx.fillStyle = "rgba(255, 255, 255, 0.54)";
      ctx.beginPath();
      ctx.ellipse(-4.5 + py * 2.5, -10.5, 5.2, 2.2, -0.22, 0, Math.PI * 2);
      ctx.fill();

      /* Vầng trăng khuyết lơ lửng trên đỉnh đầu */
      var moonBob = Math.sin(t * 2.8) * 1.6;
      var moonX = py * 2.4;
      var moonY = (isSleep ? -18.5 : -21.2) + moonBob;
      P.drawAura(ctx, moonX, moonY, 10.5, "rgba(255, 238, 178, 0.44)");
      P.drawCrescent(ctx, moonX, moonY, 5.4, pal.accent, op * 0.98, -0.28 + Math.sin(t * 1.8) * 0.12);

      if (!isSleep) {
        P.drawStar(ctx, moonX + 9.2, moonY - 1.5, 2.8 + Math.sin(t * 4.5) * 0.5, "#ffffff", op * 0.9, t * 1.6);
      }

      /* Khuôn mặt 2.5D đồng bộ MascotFaceManager */
      P.drawFace25D(ctx, py * 4.5, isSleep ? 2.2 : 0.8, 5.2, 2.9, pal, expr, py, false, op);
      ctx.restore();

      /* 2 hạt tinh thể nhỏ lơ lửng dưới thân mây */
      if (!isSleep) {
        var sp1Y = 16.5 + Math.sin(t * 3.4) * 1.8;
        var sp2Y = 15.2 + Math.cos(t * 3.1) * 1.8;
        P.drawStar(ctx, -9.5 - py * 2, sp1Y, 2.6, pal.accent, op * 0.78, t);
        P.drawStar(ctx, 10.0 - py * 2, sp2Y, 2.2, pal.core, op * 0.72, -t * 1.2);
      }

      ctx.restore();
    }
  });
})(window);