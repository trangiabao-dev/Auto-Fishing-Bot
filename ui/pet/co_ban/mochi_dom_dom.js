(function (global) {
  "use strict";
  var Reg = global.MascotRegistry;
  var P = global.MascotPrimitives;
  if (!Reg || !P) return;

  /* FIREFLY MOCHI — Mochi Đom Đóm (Không đuôi dây dài) */
  Reg.register({
    id: "firefly_mochi",
    name: "Mochi Đom Đóm",
    tag: "Đêm Đom Đóm",
    group: "classic",
    originTheme: "firefly",
    avatarView: { cx: 32, cy: 36, sc: 0.86, yaw: 0.16 },
    draw: function (ctx, pal, expr, st) {
      var py = (st.yaw || 0) * 0.56;
      var ay = Math.abs(py);
      var t = st.timeSec || 0;
      var op = st.opacity === undefined ? 1.0 : st.opacity;
      var isSleep = expr === "sleep";

      ctx.save();
      P.applyLocalTransform(ctx, st);

      var pulse = 0.90 + Math.sin(t * (isSleep ? 1.8 : 3.6)) * 0.10;
      P.drawAura(ctx, 0, 2, (isSleep ? 30 : 42) * pulse, pal.glow);

      /* Đốm đom đóm li ti bay quanh (nửa sau) */
      var specks = [
        { rx: 24, ry: 11, sp: 1.55, ph: 0.4, r: 2.3 },
        { rx: 20, ry: 14, sp: -1.9, ph: 2.6, r: 1.9 },
        { rx: 26, ry: 9,  sp: 1.25, ph: 4.5, r: 2.1 }
      ];
      function drawSpeck(spObj, isFront) {
        var a = t * spObj.sp + spObj.ph;
        var z = Math.sin(a);
        if ((isFront && z < 0) || (!isFront && z >= 0)) return;
        var sx = Math.cos(a) * spObj.rx;
        var sy = Math.sin(a) * spObj.ry - 2 + Math.cos(t * 2.6 + spObj.ph) * 2.5;
        var tw = 0.55 + 0.45 * Math.sin(t * 5.2 + spObj.ph);
        P.drawAura(ctx, sx, sy, spObj.r * 3.0, "rgba(255, 240, 160, " + (0.45 * tw * op).toFixed(2) + ")");
        ctx.fillStyle = "#fff8cc";
        ctx.globalAlpha = op * (0.72 + 0.28 * tw);
        ctx.beginPath();
        ctx.arc(sx, sy, spObj.r * (0.85 + 0.2 * z), 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = op;
      }

      if (!isSleep) {
        for (var b = 0; b < specks.length; b++) drawSpeck(specks[b], false);
      }

      ctx.save();
      ctx.rotate((st.headTilt || 0) * 0.65);

      /* 2 tai mèo đàn hồi uốn cong mềm */
      var earTwL = (!isSleep && Math.sin(t * 2.9) > 0.86) ? -0.18 : Math.sin(t * 3.2) * 0.06;
      var earTwR = (!isSleep && Math.sin(t * 3.3 + 1.4) > 0.88) ? 0.18 : -Math.sin(t * 3.2) * 0.06;
      for (var e = -1; e <= 1; e += 2) {
        ctx.save();
        ctx.translate(-py * 2.4 + e * (10.2 - ay * 1.5), isSleep ? -9.5 : -11.5);
        ctx.rotate(e * 0.26 - py * 0.10 + (e < 0 ? earTwL : earTwR));

        var eg = ctx.createLinearGradient(0, -11, 0, 5);
        eg.addColorStop(0.0, pal.mid);
        eg.addColorStop(0.55, pal.core);
        eg.addColorStop(1.0, "#ffffff");
        ctx.fillStyle = eg;
        ctx.beginPath();
        ctx.moveTo(-5.2, 4.5);
        ctx.quadraticCurveTo(-2.5, -10.5, e * 1.8, -11.2);
        ctx.quadraticCurveTo(4.2, -9.2, 5.2, 4.5);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = pal.blush;
        ctx.beginPath();
        ctx.moveTo(-2.5, 3.0);
        ctx.quadraticCurveTo(e * 0.6, -5.8, 2.5, 3.0);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }

      /* Thân thạch Mochi tròn đàn hồi */
      var jellyBreath = Math.sin(t * (isSleep ? 1.6 : 3.2)) * 0.038;
      ctx.save();
      ctx.scale((isSleep ? 1.09 : 1.0) + jellyBreath, (isSleep ? 0.84 : 1.0) - jellyBreath);

      var mg = ctx.createRadialGradient(-3 + py * 3.8, -6, 2, 0, 2, 21);
      mg.addColorStop(0.0, "#ffffff");
      mg.addColorStop(0.58, pal.core);
      mg.addColorStop(0.90, pal.mid);
      mg.addColorStop(1.0, pal.deep);
      ctx.fillStyle = mg;
      ctx.beginPath();
      ctx.moveTo(0, -15.5);
      ctx.bezierCurveTo(13.5, -15.5, 19.5, -4.5, 18.8, 7.2);
      ctx.bezierCurveTo(18.2, 15.2, 9.8, 17.5, 0, 17.5);
      ctx.bezierCurveTo(-9.8, 17.5, -18.2, 15.2, -18.8, 7.2);
      ctx.bezierCurveTo(-19.5, -4.5, -13.5, -15.5, 0, -15.5);
      ctx.closePath();
      ctx.fill();

      /* Lõi đom đóm phát sáng ấm áp bên trong bụng thạch */
      var coreX = py * 2.5;
      var coreY = 7.2;
      var cg = ctx.createRadialGradient(coreX, coreY, 1.0, coreX, coreY, 10.5 * pulse);
      cg.addColorStop(0.0, "rgba(255, 252, 220, 0.95)");
      cg.addColorStop(0.48, "rgba(255, 232, 138, 0.56)");
      cg.addColorStop(1.0, "rgba(255, 214, 110, 0)");
      ctx.fillStyle = cg;
      ctx.beginPath();
      ctx.arc(coreX, coreY, 10.5 * pulse, 0, Math.PI * 2);
      ctx.fill();

      /* Vệt bóng thạch trong suốt trên trán */
      ctx.fillStyle = "rgba(255, 255, 255, 0.62)";
      ctx.beginPath();
      ctx.ellipse(-6.2 + py * 2.2, -8.8, 4.8, 2.2, -0.35, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      /* Khuôn mặt 2.5D đồng bộ MascotFaceManager */
      P.drawFace25D(ctx, py * 4.6, isSleep ? 1.8 : 0.4, 5.4, 2.9, pal, expr, py, false, op);
      ctx.restore();

      /* Đốm đom đóm bay phía trước */
      if (!isSleep) {
        for (var f = 0; f < specks.length; f++) drawSpeck(specks[f], true);
      }

      ctx.restore();
    }
  });
})(window);