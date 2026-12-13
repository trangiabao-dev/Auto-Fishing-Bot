(function (global) {
  "use strict";
  var Reg = global.MascotRegistry;
  var P = global.MascotPrimitives;
  if (!Reg || !P) return;

  /* Đăng ký bảng màu Hỏa chuẩn từ ảnh gốc (#ff2608 -> #ff7a02 -> #ffe33b) */
  Reg.registerPalette("hoa_tinh_linh", {
    core: "#fffda6",
    mid: "#ff7a02",
    deep: "#ff2608",
    accent: "#ffe33b",
    patch: "#7a2614",
    blush: "rgba(255, 118, 128, 0.62)",
    eye: "#3b1c12",
    glow: "rgba(255, 134, 48, 0.44)",
    spark: ["#fff5b8", "#ffae42", "#ff5b36"]
  });

  /* 72 điểm viền chuẩn trích xuất từ ảnh gốc + tinh chỉnh nhẹ khe trái */
  var BASE_FLAME_PTS = [
    [-3.04, -25.84], [-4.13, -24.68], [-3.69, -22.83], [-3.29, -20.85], [-3.45, -18.86],
    [-4.25, -17.03], [-5.28, -15.29], [-6.48, -13.62], [-7.77, -11.99], [-9.01, -10.34],
    [-9.9, -7.8],    [-10.6, -5.6],   [-11.5, -5.7],   [-12.1, -8.3],   [-12.7, -10.5],
    [-14.0, -8.6],   [-14.88, -6.93], [-15.7, -5.1],   [-16.44, -3.24], [-16.83, -1.24],
    [-17.24, 0.76],  [-17.33, 2.87],  [-17.03, 4.9],   [-16.59, 6.89],  [-16.03, 8.81],
    [-15.14, 10.56], [-14.11, 12.3],  [-12.81, 13.92], [-11.41, 15.43], [-9.78, 16.67],
    [-8.11, 17.74],  [-6.33, 18.53],  [-4.41, 19.11],  [-2.46, 19.63],  [-0.39, 19.86],
    [1.72, 19.75],   [3.75, 19.43],   [5.7, 18.94],    [7.38, 18.01],   [9.2, 17.2],
    [10.82, 16.04],  [12.29, 14.65],  [13.68, 13.16],  [14.78, 11.46],  [15.8, 9.71],
    [16.46, 7.82],   [16.92, 5.84],   [17.23, 3.8],    [17.25, 1.65],   [17.08, -0.44],
    [16.79, -2.49],  [16.26, -4.44],  [15.67, -6.37],  [14.77, -8.14],  [13.55, -9.3],
    [12.74, -7.9],   [12.27, -5.97],  [11.08, -4.65],  [9.35, -4.67],   [8.45, -6.2],
    [8.51, -8.18],   [9.0, -10.14],   [9.28, -12.16],  [8.91, -14.14],  [8.45, -16.11],
    [7.8, -17.97],   [6.92, -19.7],   [5.7, -21.34],   [4.11, -22.68],  [2.5, -24.0],
    [0.78, -24.96],  [-1.1, -25.63]
  ];

  function warpPt(x, y, o) {
    var h = (19.86 - y) / 45.7;
    if (h < 0) h = 0;
    if (h > 1) h = 1;
    var h2 = h * h;
    var sway = (
      Math.sin(o.t * o.speed - h * 4.1 + o.phase) * o.amp * 16.0 +
      Math.sin(o.t * o.speed * 1.78 - h * 6.8 + o.phase + 0.7) * o.amp * 4.5
    ) * h2;
    var bend = -o.vxBend * h2;
    var lift = -Math.cos(o.t * o.speed - h * 3.4 + o.phase) * o.amp * 4.8 * h2;
    return [x * o.sx + sway + bend, y * o.sy + o.yOff + lift];
  }

  function deformFlamePoints(o) {
    var out = [];
    for (var i = 0; i < BASE_FLAME_PTS.length; i++) {
      out.push(warpPt(BASE_FLAME_PTS[i][0], BASE_FLAME_PTS[i][1], o));
    }
    return out;
  }

  function traceClosedSpline(ctx, pts, scale, yShift) {
    var n = pts.length;
    var s = scale || 1.0;
    var ys = yShift || 0;
    var mx0 = (pts[n - 1][0] + pts[0][0]) * 0.5 * s;
    var my0 = (pts[n - 1][1] + pts[0][1]) * 0.5 * s + ys;
    ctx.beginPath();
    ctx.moveTo(mx0, my0);
    for (var i = 0; i < n; i++) {
      var next = pts[(i + 1) % n];
      var mx = (pts[i][0] + next[0]) * 0.5 * s;
      var my = (pts[i][1] + next[1]) * 0.5 * s + ys;
      ctx.quadraticCurveTo(pts[i][0] * s, pts[i][1] * s + ys, mx, my);
    }
    ctx.closePath();
  }

  function drawStar4(ctx, x, y, r, color, alpha) {
    ctx.save();
    ctx.translate(x, y);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(0, -r);
    ctx.quadraticCurveTo(r * 0.18, -r * 0.18, r, 0);
    ctx.quadraticCurveTo(r * 0.18, r * 0.18, 0, r);
    ctx.quadraticCurveTo(-r * 0.18, r * 0.18, -r, 0);
    ctx.quadraticCurveTo(-r * 0.18, -r * 0.18, 0, -r);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  Reg.register({
    id: "hoa_tinh_linh",
    name: "Tiểu Hỏa Linh",
    tag: "Nguyên Tố Hỏa",
    group: "element",
    originTheme: "hoa_tinh_linh",
    fxType: "fire",
    motionProfile: "pendulum_scale",
    avatarView: { cx: 32, cy: 36, sc: 0.94, yaw: 0.12 },

    draw: function (ctx, pal, expr, st) {
      var t = st.timeSec || 0;
      var op = st.opacity === undefined ? 1.0 : st.opacity;
      var py = (st.yaw || 0) * 0.55;
      var isSleep = expr === "sleep";
      var act = st.actionType || "";
      var actT = st.actionTime || 0;

      var rawVx = st.vx || 0;
      var vxBend = Math.max(-5.2, Math.min(5.2, rawVx * 0.036));
      var flare = (expr === "happy" || expr === "surprised") ? 0.45 : 0;
      if (act === "elemental_cast") {
        flare = actT < 0.48 ? -0.35 * (actT / 0.48) : 0.75 * Math.sin(Math.min(1, (actT - 0.48) / 0.65) * Math.PI);
      } else if (act === "sneeze") {
        flare = actT < 0.42 ? -0.25 * (actT / 0.42) : 0.45 * Math.max(0, 1 - (actT - 0.42) / 0.45);
      }

      ctx.save();
      P.applyLocalTransform(ctx, st);
      ctx.scale(1.05, 1.05);

      /* Quầng sáng ấm nhẹ phía sau */
      P.drawAura(ctx, 0, 2, isSleep ? 28 : 38, pal.glow);

      var warpOpts = {
        t: t,
        speed: isSleep ? 1.65 : 3.0,
        amp: isSleep ? 0.025 : 0.10,
        vxBend: isSleep ? 0 : vxBend,
        sx: isSleep ? 1.04 : (1 - flare * 0.025),
        sy: isSleep ? 0.78 : (1 + flare * 0.08),
        yOff: isSleep ? 3.2 : 0,
        phase: 0
      };
      var pts = deformFlamePoints(warpOpts);

      /* Thân lửa 72 điểm */
      var fg = ctx.createLinearGradient(0, -25, 0, 20);
      fg.addColorStop(0.00, pal.deep);
      fg.addColorStop(0.28, pal.deep);
      fg.addColorStop(0.56, pal.mid);
      fg.addColorStop(0.84, pal.accent);
      fg.addColorStop(1.00, pal.accent);
      ctx.fillStyle = fg;
      traceClosedSpline(ctx, pts, 1.0, 0);
      ctx.fill();

      /* Lớp lửa lồng lệch pha bên trong tạo chiều sâu lửa đang cháy */
      if (!isSleep) {
        var midPts = deformFlamePoints({
          t: t,
          speed: warpOpts.speed * 1.05,
          amp: warpOpts.amp * 0.88,
          vxBend: warpOpts.vxBend * 0.82,
          sx: warpOpts.sx,
          sy: warpOpts.sy,
          yOff: warpOpts.yOff,
          phase: 0.55
        });
        var mg = ctx.createLinearGradient(0, -18, 0, 17);
        mg.addColorStop(0.0, "rgba(255, 210, 64, 0.44)");
        mg.addColorStop(0.7, "rgba(255, 130, 24, 0.16)");
        mg.addColorStop(1.0, "rgba(255, 110, 10, 0.0)");
        ctx.fillStyle = mg;
        traceClosedSpline(ctx, midPts, 0.78, 2.8);
        ctx.fill();
      }

      /* Giọt sáng vàng nhạt trong suốt ở bụng lửa */
      var coreOpts = {
        t: t,
        speed: warpOpts.speed,
        amp: warpOpts.amp * 0.72,
        vxBend: warpOpts.vxBend * 0.72,
        sx: warpOpts.sx,
        sy: warpOpts.sy,
        yOff: warpOpts.yOff,
        phase: 0.45
      };
      var cBot = warpPt(0, 17.0, coreOpts);
      var cTip = warpPt(0, -5.5, coreOpts);
      var cL1 = warpPt(-10.5, 16.0, coreOpts);
      var cL2 = warpPt(-10.2, 4.5, coreOpts);
      var cR1 = warpPt(10.2, 4.5, coreOpts);
      var cR2 = warpPt(10.5, 16.0, coreOpts);

      var coreG = ctx.createRadialGradient(py * 1.4, isSleep ? 9.5 : 8.8, 1.2, py * 1.2, 6.5, 12.5);
      coreG.addColorStop(0.0, pal.core);
      coreG.addColorStop(0.58, "rgba(255, 232, 118, 0.72)");
      coreG.addColorStop(1.0, "rgba(255, 165, 30, 0.0)");
      ctx.fillStyle = coreG;
      ctx.beginPath();
      ctx.moveTo(cBot[0], cBot[1]);
      ctx.bezierCurveTo(cL1[0], cL1[1], cL2[0], cL2[1], cTip[0], cTip[1]);
      ctx.bezierCurveTo(cR1[0], cR1[1], cR2[0], cR2[1], cBot[0], cBot[1]);
      ctx.closePath();
      ctx.fill();

      /* Hạt bụi sao Pyro bay nhẹ từ đỉnh lửa */
      if (!isSleep) {
        var mp = (t * 0.62) % 1;
        var mx = pts[0][0] + Math.sin(mp * 5) * 2.0;
        var my = pts[0][1] - 2.5 - mp * 10;
        drawStar4(ctx, mx, my, 2.4 * (1 - mp * 0.55), "#fff5b8", (1 - mp) * 0.85 * op);
      }

      /* Khuôn mặt (ưu tiên P.drawFaceMochi để đồng bộ MascotFaceManager) */
      ctx.save();
      ctx.rotate((st.headTilt || 0) * 0.55);
      var faceX = py * 3.8;
      var faceY = isSleep ? 9.0 : 8.0;
      if (typeof P.drawFaceMochi === "function") {
        P.drawFaceMochi(ctx, faceX, faceY, 4.9, 2.7, pal, expr, py, false, op);
      } else {
        P.drawFace25D(ctx, faceX, faceY, 4.9, 2.4, pal, expr, py, false, op);
      }
      ctx.restore();

      ctx.restore();
    }
  });
})(window);