(function (global) {
  "use strict";
  var Reg = global.MascotRegistry;
  var P = global.MascotPrimitives;
  if (!Reg || !P) return;

  Reg.registerPalette("electro_cloud", {
    core: "#f7f3ff",
    mid: "#c9a6ff",
    deep: "#7a58e6",
    accent: "#fff18a",
    patch: "#3d267a",
    blush: "rgba(255, 146, 206, 0.54)",
    eye: "#2c1759",
    glow: "rgba(176, 134, 255, 0.46)",
    spark: ["#fff49e", "#c9a6ff", "#8ceeff"]
  });

  /* Vẽ cầu plasma + vòng năng lượng ăn theo màu chủ đề (pal) */
  function drawThemedPlasmaOrb(ctx, x, y, r, pal, alpha) {
    ctx.save();
    ctx.translate(x, y);
    ctx.globalAlpha = alpha;

    /* Quầng sáng ngoài */
    P.drawAura(ctx, 0, 0, r * 2.3, pal.glow);

    /* Lõi cầu plasma chuyển sắc theo pal */
    var og = ctx.createRadialGradient(-r * 0.25, -r * 0.25, r * 0.12, 0, 0, r);
    og.addColorStop(0.0, "#ffffff");
    og.addColorStop(0.38, pal.core);
    og.addColorStop(0.75, pal.mid);
    og.addColorStop(1.0, pal.deep);
    ctx.fillStyle = og;
    ctx.beginPath();
    ctx.arc(0, 0, r, 0, Math.PI * 2);
    ctx.fill();

    /* Vòng năng lượng nghiêng bao quanh cầu */
    var ringCol = (pal.spark && pal.spark[2]) || pal.accent || pal.mid;
    ctx.rotate(-0.42);
    ctx.strokeStyle = ringCol;
    ctx.lineWidth = 1.15;
    ctx.globalAlpha = alpha * 0.88;
    ctx.beginPath();
    ctx.ellipse(0, 0, r * 1.48, r * 0.56, 0, 0, Math.PI * 2);
    ctx.stroke();

    ctx.restore();
  }

  Reg.register({
    id: "electro_cloud",
    name: "Tiểu Mây Sấm Sét",
    tag: "Nguyên Tố Lôi",
    group: "element",
    originTheme: "electro_cloud",
    fxType: "electro",
    motionProfile: "electro_zip",
    avatarView: { cx: 32, cy: 34, sc: 0.72, yaw: 0.22 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.60;
      var t = st.timeSec;
      var op = st.opacity;
      var isSleep = expr === "sleep";

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, isSleep ? 34 : 44, pal.glow);

      /* Quỹ đạo 2 cầu plasma 3D */
      var orbR = isSleep ? 22 : 27;
      var orbTiltY = 0.40;
      var orbRot = -0.26 + py * 0.14;
      var baseAng = t * (isSleep ? 0.85 : (expr === "happy" ? 3.8 : 2.1));

      function orbPos(idx) {
        var a = baseAng + idx * Math.PI;
        var ox = Math.cos(a) * orbR;
        var oy = Math.sin(a) * orbR * orbTiltY;
        var rx = ox * Math.cos(orbRot) - oy * Math.sin(orbRot);
        var ry = ox * Math.sin(orbRot) + oy * Math.cos(orbRot);
        return { x: rx, y: ry + 1, z: Math.sin(a) };
      }

      var o0 = orbPos(0);
      var o1 = orbPos(1);

      if (!isSleep) {
        ctx.save();
        ctx.rotate(orbRot);
        ctx.strokeStyle = pal.mid;
        ctx.globalAlpha = op * 0.34;
        ctx.lineWidth = 1.3;
        ctx.beginPath();
        ctx.ellipse(0, 1, orbR, orbR * orbTiltY, 0, Math.PI, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      }

      if (o0.z < 0 && !isSleep) drawThemedPlasmaOrb(ctx, o0.x, o0.y, 4.4, pal, op * 0.82);
      if (o1.z < 0 && !isSleep) drawThemedPlasmaOrb(ctx, o1.x, o1.y, 4.4, pal, op * 0.82);

      /* Sừng tia sét đôi bo mềm */
      ctx.save();
      ctx.rotate(st.headTilt * 0.7);
      var hornPulse = isSleep ? 0 : Math.sin(t * 5.2) * 0.08;
      for (var s = -1; s <= 1; s += 2) {
        ctx.save();
        ctx.translate(s * 9.5 - py * 2.4, isSleep ? -11.5 : -13.5);
        ctx.rotate(s * (0.28 + hornPulse) - py * 0.10);
        var hg = ctx.createLinearGradient(0, -13, 0, 3);
        hg.addColorStop(0, "#ffffff");
        hg.addColorStop(0.45, pal.accent);
        hg.addColorStop(1, pal.mid);
        ctx.fillStyle = hg;
        ctx.globalAlpha = isSleep ? op * 0.72 : op;
        ctx.beginPath();
        ctx.moveTo(-2.5, 2.5);
        ctx.quadraticCurveTo(-4.4, -3.5, -0.8, -5.2);
        ctx.quadraticCurveTo(-2.8, -9.2, 1.4, -13.2);
        ctx.quadraticCurveTo(3.4, -7.8, 0.9, -4.4);
        ctx.quadraticCurveTo(3.8, -1.2, 2.2, 2.5);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }
      ctx.globalAlpha = op;

      /* Thân mây giông bồng bềnh đa lớp */
      ctx.save();
      ctx.scale(isSleep ? 1.10 : 1.0, isSleep ? 0.84 : 1.0);

      var cg = ctx.createRadialGradient(-3 + py * 3.5, -7, 2, 0, 2, 24);
      cg.addColorStop(0, "#ffffff");
      cg.addColorStop(0.55, pal.core);
      cg.addColorStop(0.86, pal.mid);
      cg.addColorStop(1, pal.deep);
      ctx.fillStyle = cg;

      var puffs = [
        [-13.5, 4.5, 8.6],
        [13.5, 4.5, 8.6],
        [-8.5, 9.8, 8.5],
        [8.5, 9.8, 8.5],
        [0, 10.8, 9.2],
        [-10.5, -4.8, 9.2],
        [10.5, -4.8, 9.2],
        [0, -9.2, 10.6],
        [0, 1.0, 14.5]
      ];
      ctx.beginPath();
      for (var i = 0; i < puffs.length; i++) {
        ctx.moveTo(puffs[i][0] + puffs[i][2], puffs[i][1]);
        ctx.arc(puffs[i][0], puffs[i][1], puffs[i][2], 0, Math.PI * 2);
      }
      ctx.fill();

      /* Bóng đáy thân mây ăn theo màu chủ đề thay vì tím cố định */
      ctx.save();
      ctx.globalAlpha = op * 0.24;
      ctx.fillStyle = pal.deep;
      ctx.beginPath();
      ctx.ellipse(0, 12.5, 16.5, 6.2, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      ctx.restore();

      P.drawFace25D(ctx, py * 4.8, isSleep ? 1.5 : 0.2, 5.4, 3.0, pal, expr, py, false, op);
      ctx.restore();

      /* Đôi bàn tay mây nhỏ */
      var pawBob = isSleep ? 0 : Math.sin(t * (expr === "happy" ? 11 : 4.5)) * 2.2;
      var pawY = isSleep ? 10.5 : 10.0;
      var pawX = isSleep ? 7.2 : 12.8;
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.ellipse(-pawX + py * 2.2, pawY + pawBob, 4.1, 3.0, 0.25, 0, Math.PI * 2);
      ctx.ellipse(pawX + py * 2.2, pawY - pawBob, 4.1, 3.0, -0.25, 0, Math.PI * 2);
      ctx.fill();

      /* Nửa trước quỹ đạo & tia hồ quang điện */
      if (!isSleep) {
        ctx.save();
        ctx.rotate(orbRot);
        ctx.strokeStyle = pal.accent;
        ctx.globalAlpha = op * 0.45;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.ellipse(0, 1, orbR, orbR * orbTiltY, 0, 0, Math.PI);
        ctx.stroke();
        ctx.restore();

        if (Math.sin(t * 9.5) > 0.42) {
          var frontOrb = o0.z >= 0 ? o0 : o1;
          P.drawLightningBolt(
            ctx,
            frontOrb.x * 0.65,
            frontOrb.y * 0.65,
            9.5,
            pal.accent,
            op * 0.85,
            Math.atan2(frontOrb.y, frontOrb.x)
          );
        }
        if (o0.z >= 0) drawThemedPlasmaOrb(ctx, o0.x, o0.y, 5.2, pal, op);
        if (o1.z >= 0) drawThemedPlasmaOrb(ctx, o1.x, o1.y, 5.2, pal, op);
      } else if (Math.sin(t * 3.8) > 0.72) {
        P.drawLightningBolt(ctx, 14, -10, 7.5, pal.mid, op * 0.65, -0.6);
      }

      ctx.restore();
    }
  });
})(window);