(function (global) {
  "use strict";
  var Reg = global.MascotRegistry;
  var P = global.MascotPrimitives;
  if (!Reg || !P) return;

  /* 1. DRAGON — Tiểu Rồng Mây */
  Reg.register({
    id: "dragon",
    name: "Tiểu Rồng Mây",
    tag: "Đêm Đom Đóm",
    group: "classic",
    originTheme: "firefly",
    avatarView: { cx: 26, cy: 35, sc: 0.78, yaw: -0.65 },
    draw: function (ctx, pal, expr, st) {
      var y = st.yaw, ay = Math.abs(y), t = st.timeSec, op = st.opacity;
      ctx.save();
      var pts = [];
      for (var i = 0; i < 9; i++) {
        var frac = i / 8, pt = st.trail[i];
        var bx = st.x - y * (5 + frac * 24) + (pt.x - st.x) * 0.38;
        var curlY = 6.5 - Math.pow(frac, 1.55) * 24.5 + Math.sin(t * 3.3 - frac * 3.4) * (1.4 + frac * 2.1);
        pts.push({ x: bx, y: st.y + curlY + (pt.y - st.y) * 0.28 });
      }
      var tailGrad = ctx.createLinearGradient(pts[0].x, pts[0].y, pts[pts.length - 1].x, pts[pts.length - 1].y);
      tailGrad.addColorStop(0, pal.core); tailGrad.addColorStop(0.5, pal.mid); tailGrad.addColorStop(1, pal.deep);
      ctx.globalAlpha = op * 0.88;
      P.drawTaperedRibbon(ctx, pts, function (f) { return Math.pow(1 - f, 1.35) * 6.4 + 1.1; }, tailGrad);

      var sheenGrad = ctx.createLinearGradient(pts[0].x, pts[0].y, pts[pts.length - 1].x, pts[pts.length - 1].y);
      sheenGrad.addColorStop(0, "rgba(255,255,255,0.72)"); sheenGrad.addColorStop(0.7, "rgba(255,255,255,0.28)"); sheenGrad.addColorStop(1, "rgba(255,255,255,0)");
      P.drawTaperedRibbon(ctx, pts, function (f) { return Math.pow(1 - f, 1.35) * 2.9 + 0.5; }, sheenGrad);

      var tip = pts[pts.length - 1];
      ctx.globalAlpha = op;
      P.drawAura(ctx, tip.x, tip.y, 13.5, "rgba(255, 244, 178, 0.52)");
      P.drawStar(ctx, tip.x, tip.y, 5.4 + Math.sin(t * 4) * 0.9, pal.accent, 0.96, t);
      ctx.restore();

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 38, pal.glow);

      var flapSpeed = expr === "sleep" ? 2.4 : (expr === "happy" ? 11.5 : 6.0);
      var farSide = y >= 0 ? -1 : 1, nearSide = -farSide;
      var wgFar = ctx.createLinearGradient(0, 0, 0, -22);
      wgFar.addColorStop(0, pal.core); wgFar.addColorStop(1, "rgba(255,255,255,0.10)");
      var wgNear = ctx.createLinearGradient(0, 0, 0, -23);
      wgNear.addColorStop(0, pal.core); wgNear.addColorStop(0.55, pal.mid); wgNear.addColorStop(1, "rgba(255,255,255,0.12)");

      ctx.globalAlpha = op * 0.42;
      P.drawWing25D(ctx, farSide, y, Math.sin(t * flapSpeed), wgFar, 22, 8.8, farSide * (7 - ay * 3) - y * 4, 2);
      ctx.globalAlpha = op;

      ctx.save();
      ctx.rotate(st.headTilt);
      var headX = y * 2.2;
      var hg = ctx.createRadialGradient(headX + y * 3, -5, 2, headX, 0, 19);
      hg.addColorStop(0, "#ffffff"); hg.addColorStop(0.58, pal.core); hg.addColorStop(1, pal.mid);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.ellipse(headX, 0, 16.5, 14.5, 0, 0, Math.PI * 2); ctx.fill();

      var earWig = Math.sin(t * 3.1) * 0.08;
      ctx.fillStyle = pal.accent;
      for (var s = -1; s <= 1; s += 2) {
        ctx.save();
        ctx.translate(headX - y * 2.2 + s * (6.6 - ay * 1.3), -11.2);
        ctx.rotate(s * 0.26 - y * 0.14 + s * earWig);
        ctx.beginPath(); ctx.ellipse(0, -4.2, 2.5, 6.4, 0, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }

      var faceX = headX + y * 4.8;
      ctx.strokeStyle = pal.core;
      ctx.globalAlpha = op * 0.80;
      ctx.lineWidth = 1.6;
      ctx.lineCap = "round";
      var wDir = y >= 0 ? 1 : -1, wBx = faceX + wDir * 8.5, wSway = Math.sin(t * 4.2) * 1.5;
      ctx.beginPath();
      ctx.moveTo(wBx, 3.2);
      ctx.quadraticCurveTo(wBx + wDir * 6.5, 4.6 + wSway, wBx + wDir * 11.5, -1.2 + wSway);
      ctx.stroke();
      ctx.globalAlpha = op;

      P.drawFace25D(ctx, faceX, 0.8, 5.2, 3.0, pal, expr, y, false, op);
      ctx.restore();

      ctx.globalAlpha = op * 0.48;
      P.drawWing25D(ctx, nearSide, y, Math.sin(t * flapSpeed - 0.35), wgNear, 21, 8.2, nearSide * (8 - ay * 3) - y * 5, 5);
      ctx.globalAlpha = op;

      var pawWave = Math.sin(t * 4.5) * 1.8;
      ctx.fillStyle = pal.core;
      ctx.beginPath();
      ctx.ellipse(-5.2 + y * 1.4, 13.4 + pawWave * 0.5, 4.1, 2.9, 0.2, 0, Math.PI * 2);
      ctx.ellipse(5.2 + y * 1.4, 13.4 - pawWave * 0.5, 4.1, 2.9, -0.2, 0, Math.PI * 2);
      ctx.fill();

      P.drawStar(ctx, y * 13 + (1 - ay) * 14, -15, 4.8, pal.accent, 0.92, t * 1.4);
      ctx.restore();
    }
  });

  /* 2. SEELIE — Tinh Linh Seelie */
  Reg.register({
    id: "seelie",
    name: "Tinh Linh Seelie",
    tag: "Đêm Đom Đóm",
    group: "classic",
    originTheme: "firefly",
    avatarView: { cx: 32, cy: 35, sc: 0.84, yaw: -0.35 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.65, t = st.timeSec, op = st.opacity;
      ctx.save();
      for (var r = 0; r < 2; r++) {
        var sPts = [];
        for (var i = 0; i < 9; i++) {
          var pt = st.trail[i];
          var sw = Math.sin(t * 4.0 + i * 0.6 + r * 2.4) * (1.2 + i * 0.55);
          sPts.push({ x: pt.x - py * (4 + i * 0.7) + sw * 0.35, y: pt.y + 4 + r * 3 + sw });
        }
        var sg = ctx.createLinearGradient(sPts[0].x, sPts[0].y, sPts[sPts.length - 1].x, sPts[sPts.length - 1].y);
        sg.addColorStop(0, r === 0 ? pal.accent : pal.mid); sg.addColorStop(1, "rgba(255,255,255,0)");
        ctx.globalAlpha = op * (r === 0 ? 0.78 : 0.62);
        P.drawTaperedRibbon(ctx, sPts, function (f) { return (1 - f) * (r === 0 ? 3.2 : 2.2); }, sg);
      }
      ctx.restore();

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 42, pal.glow);

      ctx.save();
      ctx.translate(-py * 2.2, -19 + Math.sin(t * 3.0) * 1.5);
      ctx.rotate(-0.18 + py * 0.14);
      ctx.strokeStyle = pal.accent;
      ctx.lineWidth = 2.0;
      ctx.globalAlpha = op * 0.88;
      ctx.beginPath(); ctx.ellipse(0, 0, 12.5, 4.0, 0, 0, Math.PI * 2); ctx.stroke();
      var hAng = t * 2.2;
      P.drawStar(ctx, Math.cos(hAng) * 12.5, Math.sin(hAng) * 4.0, 4.2, "#ffffff", 0.95, t);
      ctx.restore();

      ctx.save();
      ctx.rotate(st.headTilt * 0.7);
      var bg = ctx.createRadialGradient(-3 + py * 4, -8, 2, 0, 0, 22);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.55, pal.core); bg.addColorStop(0.9, pal.mid); bg.addColorStop(1, pal.deep);
      ctx.fillStyle = bg;
      ctx.beginPath();
      ctx.moveTo(0, -17);
      ctx.bezierCurveTo(14, -17, 17, -2, 16, 9);
      ctx.bezierCurveTo(15, 17, 7, 19, 0, 19);
      ctx.bezierCurveTo(-7, 19, -15, 17, -16, 9);
      ctx.bezierCurveTo(-17, -2, -14, -17, 0, -17);
      ctx.closePath(); ctx.fill();

      var fl = Math.sin(t * 6.5) * 0.25;
      ctx.fillStyle = pal.core;
      ctx.globalAlpha = op * 0.75;
      ctx.save(); ctx.translate(-14, 1); ctx.rotate(-0.4 + fl);
      ctx.beginPath(); ctx.ellipse(-3, 0, 5.2, 2.8, 0, 0, Math.PI * 2); ctx.fill(); ctx.restore();
      ctx.save(); ctx.translate(14, 1); ctx.rotate(0.4 - fl);
      ctx.beginPath(); ctx.ellipse(3, 0, 5.2, 2.8, 0, 0, Math.PI * 2); ctx.fill(); ctx.restore();
      ctx.globalAlpha = op;

      P.drawFace25D(ctx, py * 5.0, 1.5, 5.4, 3.0, pal, expr, py, false, op);
      ctx.restore();
      ctx.restore();
    }
  });

  /* 3. CRANE — Tiên Hạc Đèn Trời */
  Reg.register({
    id: "crane",
    name: "Tiên Hạc Đèn Trời",
    tag: "Bến Hoàng Hôn",
    group: "classic",
    originTheme: "sunset",
    avatarView: { cx: 32, cy: 38, sc: 0.76, yaw: 0.65 },
    draw: function (ctx, pal, expr, st) {
      var y = st.yaw, ay = Math.abs(y), t = st.timeSec, op = st.opacity;
      ctx.save();
      for (var r = 0; r < 2; r++) {
        var pts = [];
        for (var i = 0; i < st.trail.length; i++) {
          var pt = st.trail[i];
          var sw = Math.sin(t * 4.0 + i * 0.5 + r * 2.1) * (2.2 + i * 0.4);
          pts.push({ x: pt.x - y * 5 + sw * 0.35, y: pt.y + 5 + sw });
        }
        var rg = ctx.createLinearGradient(pts[0].x, pts[0].y, pts[pts.length - 1].x, pts[pts.length - 1].y);
        rg.addColorStop(0, r === 0 ? pal.accent : pal.deep); rg.addColorStop(1, "rgba(255,255,255,0)");
        ctx.globalAlpha = op * (r === 0 ? 0.72 : 0.60);
        P.drawTaperedRibbon(ctx, pts, function (f) { return (1 - f * 0.85) * (r === 0 ? 3.2 : 2.1); }, rg);
      }
      ctx.restore();

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 40, pal.glow);

      var flapSpeed = expr === "sleep" ? 2.2 : (expr === "happy" ? 10.5 : 5.4);
      var farSide = y >= 0 ? -1 : 1, nearSide = -farSide;
      var wFar = ctx.createLinearGradient(0, 0, 0, -28);
      wFar.addColorStop(0, pal.core); wFar.addColorStop(0.6, pal.mid); wFar.addColorStop(1, "rgba(255,255,255,0.16)");
      var wNear = ctx.createLinearGradient(0, 0, 0, -30);
      wNear.addColorStop(0, "#ffffff"); wNear.addColorStop(0.55, pal.mid); wNear.addColorStop(1, pal.deep);

      var bodyX = -y * 4.5, headX = y * 7.2;
      ctx.globalAlpha = op * 0.78;
      P.drawWing25D(ctx, farSide, y, Math.sin(t * flapSpeed), wFar, 30, 10.5, bodyX + farSide * (9 - ay * 3), 2);
      ctx.globalAlpha = op;

      var bg = ctx.createRadialGradient(bodyX + y * 3, -2, 3, bodyX, 4, 21);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.58, pal.core); bg.addColorStop(1, pal.deep);
      ctx.fillStyle = bg;
      ctx.beginPath(); ctx.ellipse(bodyX, 5, 16.5, 13.0, -y * 0.08, 0, Math.PI * 2); ctx.fill();

      P.drawWing25D(ctx, nearSide, y, Math.sin(t * flapSpeed - 0.3), wNear, 29, 10.0, bodyX + nearSide * (9 - ay * 3.5), 4);

      ctx.save();
      ctx.translate(headX, -7.5);
      ctx.rotate(st.headTilt);
      var hg = ctx.createRadialGradient(y * 2.5, -3, 2, 0, 0, 14.5);
      hg.addColorStop(0, "#ffffff"); hg.addColorStop(0.7, pal.core); hg.addColorStop(1, pal.mid);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.arc(0, 0, 12.8, 0, Math.PI * 2); ctx.fill();

      ctx.save();
      ctx.translate(-y * 3.5, -11);
      ctx.rotate(-y * 0.32 + Math.sin(t * 3.8) * 0.1);
      ctx.fillStyle = pal.accent;
      ctx.beginPath(); ctx.ellipse(-y * 1.5, -4, 2.7, 7.2, -y * 0.2, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = pal.deep;
      ctx.beginPath(); ctx.ellipse(y * 1.2, -3, 2.1, 5.8, y * 0.12, 0, Math.PI * 2); ctx.fill();
      ctx.restore();

      var faceX = y * 4.2, bw = (1 - ay) * 2.6, bh = ay * 2.3;
      ctx.fillStyle = "#ffae54";
      ctx.beginPath();
      ctx.moveTo(faceX + y * 5.0 - bw, 0.5 - bh);
      ctx.lineTo(faceX + y * 5.0 + bw, 0.5 + bh);
      ctx.lineTo(faceX + y * 13.5, 3.2 - ay * 1.9);
      ctx.closePath(); ctx.fill();

      P.drawFace25D(ctx, faceX, -0.5, 4.4, 2.6, pal, expr, y, true, op);
      ctx.restore();

      P.drawStar(ctx, -y * 15, -14, 4.6, pal.accent, 0.85, -t);
      ctx.restore();
    }
  });

  /* 4. LANTERN SPIRIT — Tiểu Đèn Lồng */
  Reg.register({
    id: "lantern_spirit",
    name: "Tiểu Đèn Lồng",
    tag: "Bến Hoàng Hôn",
    group: "classic",
    originTheme: "sunset",
    avatarView: { cx: 32, cy: 30, sc: 0.76, yaw: 0.20 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.6, t = st.timeSec, op = st.opacity;
      var flicker = 0.92 + Math.sin(t * 6.5) * 0.08;

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 44 * flicker, pal.glow);

      var sw = Math.max(-7, Math.min(7, -st.vx * 0.05)) + Math.sin(t * 3.6) * 2.5;
      ctx.strokeStyle = pal.deep; ctx.lineWidth = 2.0; ctx.lineCap = "round";
      ctx.beginPath(); ctx.moveTo(0, 16); ctx.quadraticCurveTo(sw * 0.5, 22, sw, 28); ctx.stroke();
      ctx.fillStyle = pal.accent;
      ctx.beginPath(); ctx.ellipse(sw, 29.5, 2.4, 3.6, sw * -0.05, 0, Math.PI * 2); ctx.fill();

      ctx.save();
      ctx.rotate(st.headTilt * 0.6);
      var lg = ctx.createRadialGradient(py * 2, 2, 2, 0, 0, 21);
      lg.addColorStop(0, "#ffffff"); lg.addColorStop(0.45, pal.accent); lg.addColorStop(0.82, pal.mid); lg.addColorStop(1, pal.deep);
      ctx.fillStyle = lg;
      ctx.beginPath();
      ctx.moveTo(-12, -14); ctx.quadraticCurveTo(0, -18, 12, -14);
      ctx.bezierCurveTo(18, -8, 18, 7, 11, 14);
      ctx.quadraticCurveTo(0, 17, -11, 14);
      ctx.bezierCurveTo(-18, 7, -18, -8, -12, -14);
      ctx.closePath(); ctx.fill();

      ctx.strokeStyle = "rgba(255,255,255,0.28)"; ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.moveTo(-6 + py * 2.5, -15); ctx.quadraticCurveTo(-10 + py * 3.5, 0, -5 + py * 2.5, 14.5);
      ctx.moveTo(6 + py * 2.5, -15); ctx.quadraticCurveTo(10 + py * 3.5, 0, 5 + py * 2.5, 14.5);
      ctx.stroke();

      ctx.fillStyle = pal.patch;
      ctx.beginPath(); ctx.roundRect(-8.5, -18, 17, 4.2, 2); ctx.roundRect(-7, 13.5, 14, 3.6, 1.8); ctx.fill();

      ctx.strokeStyle = pal.accent; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(0, -19.5, 3.4, Math.PI, Math.PI * 2); ctx.stroke();

      var fl = Math.sin(t * 5.2) * 0.25;
      ctx.fillStyle = pal.core; ctx.globalAlpha = op * 0.8;
      ctx.save(); ctx.translate(-15, -1); ctx.rotate(-0.2 + fl);
      ctx.beginPath(); ctx.ellipse(-3, 0, 4.5, 2.5, 0, 0, Math.PI * 2); ctx.fill(); ctx.restore();
      ctx.save(); ctx.translate(15, -1); ctx.rotate(0.2 - fl);
      ctx.beginPath(); ctx.ellipse(3, 0, 4.5, 2.5, 0, 0, Math.PI * 2); ctx.fill(); ctx.restore();
      ctx.globalAlpha = op;

      P.drawFace25D(ctx, py * 4.8, 0.5, 5.2, 2.9, pal, expr, py, false, op);
      ctx.restore();

      P.drawStar(ctx, 16, -15, 4.2, pal.accent, 0.9, t * 1.5);
      ctx.restore();
    }
  });

  /* 5. JELLYFISH — Sứa Ánh Trăng */
  Reg.register({
    id: "jellyfish",
    name: "Sứa Ánh Trăng",
    tag: "Thủy Cung Ngọc Trai",
    group: "classic",
    originTheme: "pearl",
    avatarView: { cx: 32, cy: 30, sc: 0.78, yaw: -0.25 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.65, t = st.timeSec, op = st.opacity;
      var pulseRate = expr === "sleep" ? 1.8 : (expr === "happy" ? 7.5 : 3.2);
      var pulse = Math.sin(t * pulseRate);

      ctx.save();
      P.applyLocalTransform(ctx, st);
      ctx.scale(1 + pulse * 0.08, 1 - pulse * 0.07);
      ctx.rotate(st.headTilt * 0.6);
      P.drawAura(ctx, 0, 0, 40, pal.glow);

      var dragLag = Math.max(-8, Math.min(8, -st.vx * 0.055));
      var specs = [
        { ox: -11, len: 18, phase: 0.0, w: 1.9, col: pal.mid },
        { ox: -5.5, len: 22, phase: 1.1, w: 2.0, col: pal.deep },
        { ox: 0, len: 24, phase: 2.2, w: 2.4, col: pal.core },
        { ox: 5.5, len: 22, phase: 3.3, w: 2.0, col: pal.deep },
        { ox: 11, len: 18, phase: 4.4, w: 1.9, col: pal.mid }
      ];
      ctx.lineCap = "round";
      for (var k = 0; k < specs.length; k++) {
        var sp = specs[k], bx = sp.ox - py * 2.0;
        var sw1 = Math.sin(t * 3.8 + sp.phase) * 3.2 + dragLag * 0.45;
        var sw2 = Math.cos(t * 3.4 + sp.phase) * 4.0 + dragLag;
        var tg = ctx.createLinearGradient(bx, 6, bx + sw2, 6 + sp.len);
        tg.addColorStop(0, sp.col); tg.addColorStop(1, "rgba(255,255,255,0)");
        ctx.strokeStyle = tg; ctx.lineWidth = sp.w; ctx.globalAlpha = op * 0.85;
        ctx.beginPath(); ctx.moveTo(bx, 6);
        ctx.quadraticCurveTo(bx + sw1, 6 + sp.len * 0.52, bx + sw2, 6 + sp.len);
        ctx.stroke();
      }
      ctx.globalAlpha = op;

      var bg = ctx.createRadialGradient(-4 + py * 4, -10, 3, 0, -2, 25);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.48, pal.mid); bg.addColorStop(0.86, pal.deep); bg.addColorStop(1, "rgba(255,255,255,0.22)");
      ctx.fillStyle = bg;
      ctx.beginPath();
      ctx.moveTo(-20, 5);
      ctx.bezierCurveTo(-22, -17, -12, -23, 0, -23);
      ctx.bezierCurveTo(12, -23, 22, -17, 20, 5);
      ctx.quadraticCurveTo(13, 11, 6.5, 7.5);
      ctx.quadraticCurveTo(0, 12, -6.5, 7.5);
      ctx.quadraticCurveTo(-13, 11, -20, 5);
      ctx.closePath(); ctx.fill();

      ctx.fillStyle = "rgba(255, 255, 255, 0.52)";
      ctx.beginPath(); ctx.ellipse(-6.5 - py * 3.5, -12.5, 6.2, 2.8, -0.35 + py * 0.15, 0, Math.PI * 2); ctx.fill();

      P.drawFace25D(ctx, py * 5.0, -3, 5.8, 3.0, pal, expr, py, false, op);
      P.drawStar(ctx, 12 - py * 3.5, -16.5, 4.8, pal.accent, 0.92, t * 1.2);
      ctx.restore();
    }
  });

  /* 6. KOI — Bé Cá Koi */
  Reg.register({
    id: "koi",
    name: "Bé Cá Koi",
    tag: "Thủy Cung Ngọc Trai",
    group: "classic",
    originTheme: "pearl",
    avatarView: { cx: 25, cy: 33, sc: 0.82, yaw: -0.85 },
    draw: function (ctx, pal, expr, st) {
      var y = st.yaw, ay = Math.abs(y), t = st.timeSec, op = st.opacity;
      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 38, pal.glow);

      var sw = Math.sin(t * (expr === "happy" ? 10.5 : 5.2)) * 3.4;
      var rx0 = -y * 11.5, txTip = rx0 - y * 18.5, txMid = rx0 - y * 13.2;
      if (ay > 0.06) {
        var tg = ctx.createLinearGradient(rx0, 0, txTip, 0);
        tg.addColorStop(0, pal.mid); tg.addColorStop(0.55, pal.deep); tg.addColorStop(1, "rgba(255, 255, 255, 0.22)");
        ctx.fillStyle = tg; ctx.globalAlpha = op * 0.86;
        ctx.beginPath();
        ctx.moveTo(rx0, -3.5);
        ctx.bezierCurveTo(rx0 - y * 9, -15 + sw * 0.4, txTip + y * 2, -14 + sw, txTip, -8.5 + sw);
        ctx.quadraticCurveTo(txMid, sw * 0.5, txTip, 8.5 + sw);
        ctx.bezierCurveTo(txTip + y * 2, 14 + sw, rx0 - y * 9, 15 + sw * 0.4, rx0, 3.5);
        ctx.closePath(); ctx.fill();
        ctx.globalAlpha = op;
      }

      ctx.save();
      ctx.rotate(st.headTilt * 0.65);
      var bg = ctx.createRadialGradient(y * 3.5, -5, 2.5, 0, 0, 19);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.68, pal.core); bg.addColorStop(1, pal.mid);
      ctx.fillStyle = bg;
      ctx.beginPath(); ctx.ellipse(0, 0, 16.2, 13.2, 0, 0, Math.PI * 2); ctx.fill();

      ctx.fillStyle = pal.deep; ctx.globalAlpha = op * 0.42;
      ctx.beginPath(); ctx.ellipse(-y * 3.2, -7.2, 6.2, 3.4, -y * 0.22, 0, Math.PI * 2); ctx.fill();

      var finBob = Math.sin(t * 5.8) * 0.18;
      ctx.save();
      ctx.translate(-y * 2.5, 3.2); ctx.rotate(y * 0.35 + finBob);
      ctx.fillStyle = pal.mid; ctx.globalAlpha = op * 0.38;
      ctx.beginPath(); ctx.ellipse(0, 0, 5.4, 3.2, 0, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
      ctx.globalAlpha = op;

      P.drawFace25D(ctx, y * 4.8, 1.5, 5.2, 2.8, pal, expr, y, false, op);
      ctx.restore();

      var bubY = -12.5 - ((t * 8) % 7);
      ctx.strokeStyle = "rgba(220, 248, 255, 0.68)"; ctx.lineWidth = 1.4;
      ctx.beginPath(); ctx.arc(y * 13.5, bubY, 2.8, 0, Math.PI * 2); ctx.stroke();

      P.drawStar(ctx, rx0 - y * 12, -8 + sw * 0.6, 4.4, pal.mid, 0.84, t * 1.2);
      ctx.restore();
    }
  });

  /* 7. KITSUNE — Hồ Ly 3 Đuôi */
  Reg.register({
    id: "kitsune",
    name: "Hồ Ly 3 Đuôi",
    tag: "Đêm Anh Đào",
    group: "classic",
    originTheme: "sakura_night",
    avatarView: { cx: 21, cy: 31, sc: 0.66, yaw: -0.75 },
    draw: function (ctx, pal, expr, st) {
      var y = st.yaw, ay = Math.abs(y), t = st.timeSec, op = st.opacity;
      ctx.save();
      var spreads = [-0.52, 0, 0.52];
      for (var k = 0; k < 3; k++) {
        var sp = spreads[k], tPts = [];
        for (var i = 0; i < 9; i++) {
          var pt = st.trail[i], frac = i / 8;
          var fanX = -y * (4 + i * 2.1) + (1 - ay) * sp * (10 + i * 1.8);
          var fanY = sp * (3 + i * 2.4) * (0.45 + ay * 0.55) + Math.sin(t * 3.4 + i * 0.45 + k * 1.4) * (1.2 + frac * 2.2);
          tPts.push({ x: pt.x + fanX, y: pt.y + 5 + fanY });
        }
        var tg = ctx.createLinearGradient(tPts[0].x, tPts[0].y, tPts[tPts.length - 1].x, tPts[tPts.length - 1].y);
        tg.addColorStop(0, pal.mid); tg.addColorStop(0.55, pal.deep); tg.addColorStop(0.82, pal.core); tg.addColorStop(1, "#ffffff");
        P.drawTaperedRibbon(ctx, tPts, function (f) {
          return Math.sin(Math.pow(f, 0.78) * Math.PI) * 7.8 + (1 - f) * 2.2 + 0.8;
        }, tg);
      }
      ctx.restore();

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 38, pal.glow);

      var bodyX = -y * 4.5;
      var bg = ctx.createRadialGradient(bodyX + y * 2, 6, 2, bodyX, 9, 16.5);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.65, pal.core); bg.addColorStop(1, pal.mid);
      ctx.fillStyle = bg;
      ctx.beginPath(); ctx.ellipse(bodyX, 9.5, 13.8, 10.2, 0, 0, Math.PI * 2); ctx.fill();

      var paw = expr === "sleep" ? 0 : Math.sin(t * 5.0) * 2.2;
      ctx.fillStyle = pal.mid;
      ctx.beginPath();
      ctx.ellipse(bodyX - 5.5 + y * 2, 17.2 + paw * 0.5, 3.9, 2.7, 0.2, 0, Math.PI * 2);
      ctx.ellipse(bodyX + 5.5 + y * 2, 17.2 - paw * 0.5, 3.9, 2.7, -0.2, 0, Math.PI * 2);
      ctx.fill();

      ctx.save();
      ctx.translate(y * 3.2, -2);
      ctx.rotate(st.headTilt);

      var twitchL = expr !== "sleep" && Math.sin(t * 2.7) > 0.85 ? -0.22 : 0;
      var twitchR = expr !== "sleep" && Math.sin(t * 3.1 + 1.5) > 0.88 ? 0.2 : 0;
      for (var e = -1; e <= 1; e += 2) {
        ctx.save();
        ctx.translate(-y * 2.6 + e * (9.2 - ay * 1.8), -9.5);
        ctx.rotate(e * 0.26 - y * 0.10 + (e < 0 ? twitchL : twitchR));
        var eg = ctx.createLinearGradient(0, -14, 0, 4);
        eg.addColorStop(0, pal.deep); eg.addColorStop(0.5, pal.core); eg.addColorStop(1, "#ffffff");
        ctx.fillStyle = eg;
        ctx.beginPath(); ctx.moveTo(-5.4, 4); ctx.quadraticCurveTo(0, -15.5, 5.4, 4); ctx.closePath(); ctx.fill();
        ctx.fillStyle = pal.mid;
        ctx.beginPath(); ctx.moveTo(-2.5, 2); ctx.quadraticCurveTo(0, -8.5, 2.5, 2); ctx.closePath(); ctx.fill();
        ctx.restore();
      }

      var hg = ctx.createRadialGradient(y * 3, -4, 2, 0, 0, 17.5);
      hg.addColorStop(0, "#ffffff"); hg.addColorStop(0.65, pal.core); hg.addColorStop(1, pal.mid);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.ellipse(0, 0, 16.5, 13.8, 0, 0, Math.PI * 2); ctx.fill();

      P.drawSakuraFlower(ctx, -8.5 - y * 2.4, -10.5, 1.0, pal);
      P.drawFace25D(ctx, y * 5.0, 0.5, 5.2, 3.0, pal, expr, y, false, op);
      ctx.restore();
      ctx.restore();
    }
  });

  /* 8. SAKURA BUNNY — Thỏ Tuyết Đào */
  Reg.register({
    id: "sakura_bunny",
    name: "Thỏ Tuyết Đào",
    tag: "Đêm Anh Đào",
    group: "classic",
    originTheme: "sakura_night",
    avatarView: { cx: 32, cy: 38, sc: 0.78, yaw: 0.25 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.68, ay = Math.abs(py), t = st.timeSec, op = st.opacity;
      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 40, pal.glow);

      ctx.fillStyle = "#ffffff";
      ctx.beginPath(); ctx.arc(-py * 13, 12, 5.4, 0, Math.PI * 2); ctx.fill();

      var bg = ctx.createRadialGradient(py * 2, 4, 2, 0, 8, 16.5);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.7, pal.core); bg.addColorStop(1, pal.mid);
      ctx.fillStyle = bg;
      ctx.beginPath(); ctx.ellipse(0, 8.5, 14.5, 11.5, 0, 0, Math.PI * 2); ctx.fill();

      var hop = expr === "sleep" ? 0 : Math.sin(t * 4.8) * 1.8;
      ctx.fillStyle = pal.mid;
      ctx.beginPath();
      ctx.ellipse(-6.5 + py * 2.5, 16 + hop, 4.0, 2.8, 0.2, 0, Math.PI * 2);
      ctx.ellipse(6.5 + py * 2.5, 16 - hop, 4.0, 2.8, -0.2, 0, Math.PI * 2);
      ctx.fill();

      ctx.save();
      ctx.rotate(st.headTilt);
      var earBounce = Math.sin(t * 3.4) * 0.09;
      for (var e = -1; e <= 1; e += 2) {
        ctx.save();
        ctx.translate(-py * 2.8 + e * (7.2 - ay * 1.4), -13);
        ctx.rotate(e * (0.20 + earBounce) - py * 0.14);
        var eg = ctx.createLinearGradient(0, -18, 0, 4);
        eg.addColorStop(0, pal.mid); eg.addColorStop(0.45, pal.core); eg.addColorStop(1, "#ffffff");
        ctx.fillStyle = eg;
        ctx.beginPath(); ctx.ellipse(0, -8, 4.6, 11.2, 0, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = pal.blush;
        ctx.beginPath(); ctx.ellipse(0, -8, 2.3, 7.2, 0, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }

      var hg = ctx.createRadialGradient(-2 + py * 3.5, -8, 2, 0, -4, 17.5);
      hg.addColorStop(0, "#ffffff"); hg.addColorStop(0.68, pal.core); hg.addColorStop(1, pal.mid);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.ellipse(0, -4, 17.0, 14.0, 0, 0, Math.PI * 2); ctx.fill();

      P.drawSakuraFlower(ctx, 8.5 - py * 2.5, -13.5, 1.05, pal);
      P.drawFace25D(ctx, py * 5.0, -3.5, 5.4, 3.0, pal, expr, py, false, op);
      ctx.restore();
      ctx.restore();
    }
  });

  /* 9. SMOKE CAT — Linh Miêu Khói */
  function drawMiniMoth(ctx, mx, my, depthScale, pal, t, op) {
    var mf = Math.abs(Math.cos(t * 9.5));
    ctx.save();
    ctx.translate(mx, my);
    ctx.scale(depthScale, depthScale);
    ctx.fillStyle = pal.mid;
    ctx.globalAlpha = op * 0.92;
    ctx.beginPath();
    ctx.ellipse(-4 * mf - 1.5, 0, 5 * mf + 1.5, 3.2, -0.3, 0, Math.PI * 2);
    ctx.ellipse(4 * mf + 1.5, 0, 5 * mf + 1.5, 3.2, 0.3, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = pal.accent;
    ctx.beginPath(); ctx.arc(0, 0, 1.5, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
  }

  Reg.register({
    id: "smoke_cat",
    name: "Linh Miêu Khói",
    tag: "Ánh Trăng Hoa Khói",
    group: "classic",
    originTheme: "moon_smoke",
    avatarView: { cx: 31, cy: 34, sc: 0.76, yaw: 0.25 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.65, ay = Math.abs(py), t = st.timeSec, op = st.opacity;
      ctx.save();
      var pts = [];
      for (var i = 0; i < 9; i++) {
        var pt = st.trail[i];
        var sw = Math.sin(t * 3.4 + i * 0.5) * (1.0 + i * 0.4);
        pts.push({ x: pt.x - py * (3 + i * 0.6), y: pt.y + 8 + sw });
      }
      var sg = ctx.createLinearGradient(pts[0].x, pts[0].y, pts[pts.length - 1].x, pts[pts.length - 1].y);
      sg.addColorStop(0, pal.mid); sg.addColorStop(0.6, pal.deep); sg.addColorStop(1, "rgba(255,255,255,0)");
      ctx.globalAlpha = op * 0.72;
      P.drawTaperedRibbon(ctx, pts, function (f) { return (1 - f * 0.75) * 6.5; }, sg);
      ctx.restore();

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 42, pal.glow);

      var orbAng = t * 1.7;
      var mothX = Math.cos(orbAng) * 30, mothZ = Math.sin(orbAng);
      var mothY = -14 + Math.sin(t * 3.1) * 6 + mothZ * 3.5;
      var mothScale = 0.84 + (mothZ + 1) * 0.16;
      if (mothZ < 0) drawMiniMoth(ctx, mothX, mothY, mothScale, pal, t, op);

      var bg = ctx.createLinearGradient(0, -4, 0, 26);
      bg.addColorStop(0, pal.core); bg.addColorStop(0.58, pal.mid); bg.addColorStop(1, "rgba(154, 110, 226, 0.12)");
      ctx.fillStyle = bg;
      var wisp = Math.sin(t * 4.0) * 2.4;
      ctx.beginPath();
      ctx.moveTo(-15, 2);
      ctx.bezierCurveTo(-17, 16, -12, 24 + wisp, -6, 20);
      ctx.quadraticCurveTo(0, 26 - wisp, 6, 20);
      ctx.bezierCurveTo(12, 24 + wisp, 17, 16, 15, 2);
      ctx.closePath(); ctx.fill();

      ctx.save();
      ctx.rotate(st.headTilt);
      var tw = expr !== "sleep" && Math.sin(t * 2.5) > 0.86 ? 0.18 : 0;
      for (var s = -1; s <= 1; s += 2) {
        ctx.save();
        ctx.translate(-py * 3.2 + s * (10.8 - ay * 1.6), -13);
        ctx.rotate(s * (0.22 + tw) - py * 0.12);
        ctx.fillStyle = pal.core;
        ctx.beginPath(); ctx.moveTo(-5.8, 5); ctx.quadraticCurveTo(0, -13, 5.8, 5); ctx.closePath(); ctx.fill();
        ctx.fillStyle = pal.blush;
        ctx.beginPath(); ctx.moveTo(-2.9, 3); ctx.quadraticCurveTo(0, -7, 2.9, 3); ctx.closePath(); ctx.fill();
        ctx.restore();
      }

      var hg = ctx.createRadialGradient(-2 + py * 3.5, -10, 2, 0, -5, 19);
      hg.addColorStop(0, "#ffffff"); hg.addColorStop(0.65, pal.core); hg.addColorStop(1, pal.mid);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.ellipse(0, -5, 18, 15, 0, 0, Math.PI * 2); ctx.fill();

      var faceX = py * 5.2;
      ctx.fillStyle = pal.accent;
      ctx.beginPath();
      ctx.arc(faceX * 0.85, -13.5, 3.5, 0.4, Math.PI * 1.9);
      ctx.arc(faceX * 0.85 + 1.2, -14.2, 2.8, Math.PI * 1.8, 0.5, true);
      ctx.fill();

      P.drawFace25D(ctx, faceX, -4.5, 6.0, 3.1, pal, expr, py, false, op);
      ctx.restore();

      var paw = expr === "sleep" ? 0 : Math.sin(t * 3.8) * 1.8;
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.ellipse(-8 + py * 2.5, 10 + paw, 4.1, 2.9, -0.3, 0, Math.PI * 2);
      ctx.ellipse(8 + py * 2.5, 10 - paw, 4.1, 2.9, 0.3, 0, Math.PI * 2);
      ctx.fill();

      if (mothZ >= 0) drawMiniMoth(ctx, mothX, mothY, mothScale, pal, t, op);
      ctx.restore();
    }
  });

  /* 10. LUNA MOTH — Bé Bướm Tiên */
  Reg.register({
    id: "luna_moth",
    name: "Bé Bướm Tiên",
    tag: "Ánh Trăng Hoa Khói",
    group: "classic",
    originTheme: "moon_smoke",
    avatarView: { cx: 32, cy: 33, sc: 0.82, yaw: 0.0 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.55, t = st.timeSec, op = st.opacity;
      var flapRate = expr === "sleep" ? 2.4 : (expr === "happy" ? 12.5 : 6.8);
      var flap = 0.60 + 0.40 * Math.cos(t * flapRate);

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 44, pal.glow);

      for (var s = -1; s <= 1; s += 2) {
        var depthScale = 1 - Math.max(0, -s * py) * 0.24;
        ctx.save();
        ctx.scale(s * flap * depthScale, 1);

        var lg = ctx.createLinearGradient(2, 4, 18, 22);
        lg.addColorStop(0, pal.mid); lg.addColorStop(1, pal.deep);
        ctx.fillStyle = lg; ctx.globalAlpha = op * 0.78;
        ctx.beginPath();
        ctx.moveTo(4, 3); ctx.bezierCurveTo(17, 5, 22, 16, 13, 21); ctx.bezierCurveTo(7, 19, 4, 12, 3, 6);
        ctx.closePath(); ctx.fill();

        var ug = ctx.createLinearGradient(4, -14, 28, 6);
        ug.addColorStop(0, pal.core); ug.addColorStop(0.5, pal.mid); ug.addColorStop(1, pal.deep);
        ctx.fillStyle = ug; ctx.globalAlpha = op * 0.92;
        ctx.beginPath();
        ctx.moveTo(5, -4); ctx.bezierCurveTo(15, -18, 30, -14, 28, -1); ctx.bezierCurveTo(26, 9, 13, 10, 5, 4);
        ctx.closePath(); ctx.fill();

        P.drawStar(ctx, 16.5, -4.5, 4.4, pal.accent, 0.95, 0);
        ctx.restore();
      }
      ctx.globalAlpha = op;

      var bg = ctx.createRadialGradient(py * 2, 7, 2, 0, 9, 12);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.75, pal.core); bg.addColorStop(1, pal.mid);
      ctx.fillStyle = bg;
      ctx.beginPath(); ctx.ellipse(0, 9, 10.2, 10.6, 0, 0, Math.PI * 2); ctx.fill();

      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(-5.5, 2.2, 4.4, 0, Math.PI * 2);
      ctx.arc(0, 3.0, 4.8, 0, Math.PI * 2);
      ctx.arc(5.5, 2.2, 4.4, 0, Math.PI * 2);
      ctx.fill();

      ctx.save();
      ctx.rotate(st.headTilt * 0.7);
      ctx.strokeStyle = pal.accent; ctx.lineWidth = 2.0; ctx.lineCap = "round";
      var antWig = Math.sin(t * 4.2) * 1.2;
      ctx.beginPath();
      ctx.moveTo(-4, -14); ctx.quadraticCurveTo(-8.5, -21 + antWig, -12.5, -19.5);
      ctx.moveTo(4, -14); ctx.quadraticCurveTo(8.5, -21 - antWig, 12.5, -19.5);
      ctx.stroke();

      var hg = ctx.createRadialGradient(-2 + py * 3, -9, 2, 0, -6.5, 14.5);
      hg.addColorStop(0, "#ffffff"); hg.addColorStop(0.75, pal.core); hg.addColorStop(1, pal.mid);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.ellipse(0, -6.5, 13.4, 11.8, 0, 0, Math.PI * 2); ctx.fill();

      P.drawFace25D(ctx, py * 4.2, -5.8, 4.6, 2.6, pal, expr, py, false, op);
      ctx.restore();
      ctx.restore();
    }
  });

  /* 11. MOON OWL — Cú Mèo Trăng */
  Reg.register({
    id: "moon_owl",
    name: "Cú Mèo Trăng",
    tag: "Ánh Trăng Hoa Khói",
    group: "classic",
    originTheme: "moon_smoke",
    avatarView: { cx: 32, cy: 34, sc: 0.88, yaw: 0.15 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.60, ay = Math.abs(py), t = st.timeSec, op = st.opacity;
      var flapRate = expr === "sleep" ? 2.0 : (expr === "happy" ? 10.5 : 5.2);
      var flap = Math.sin(t * flapRate) * 0.18;

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 42, pal.glow);

      for (var s = -1; s <= 1; s += 2) {
        ctx.save();
        ctx.translate(s * (16.2 - ay * 1.5) - py * 1.6, 3.5);
        ctx.rotate(s * (0.22 + flap));
        ctx.fillStyle = pal.deep; ctx.globalAlpha = op * 0.88;
        ctx.beginPath(); ctx.ellipse(s * 1.5, 1.5, 5.2, 9.8, 0, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }
      ctx.globalAlpha = op;

      ctx.save();
      ctx.rotate(st.headTilt * 0.75);
      var bg = ctx.createRadialGradient(-2 + py * 3.5, -6, 2.5, 0, 1, 21);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.55, pal.mid); bg.addColorStop(1, pal.deep);
      ctx.fillStyle = bg;
      ctx.beginPath(); ctx.ellipse(0, 1, 17.8, 16.8, 0, 0, Math.PI * 2); ctx.fill();

      var earTw = expr !== "sleep" && Math.sin(t * 2.8) > 0.88 ? 0.12 : 0;
      for (var e = -1; e <= 1; e += 2) {
        ctx.save();
        ctx.translate(-py * 2.4 + e * (9.5 - ay * 1.4), -13.2);
        ctx.rotate(e * (0.28 + earTw) - py * 0.10);
        ctx.fillStyle = pal.deep;
        ctx.beginPath(); ctx.moveTo(-4.8, 4.2); ctx.quadraticCurveTo(0, -6.5, 4.8, 4.2); ctx.closePath(); ctx.fill();
        ctx.restore();
      }

      var bellyX = py * 4.0;
      ctx.fillStyle = pal.core; ctx.globalAlpha = op * 0.88;
      ctx.beginPath(); ctx.ellipse(bellyX, 7.6, 10.8, 8.6, 0, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = op;
      P.drawStar(ctx, bellyX, 7.2, 4.8, pal.accent, 0.96, 0);

      var faceX = py * 4.8;
      P.drawFace25D(ctx, faceX, -4.0, 5.6, 3.2, pal, expr, py, true, op);

      ctx.fillStyle = "#ffb84d";
      ctx.beginPath();
      ctx.moveTo(faceX - 2.6, -1.6); ctx.lineTo(faceX + 2.6, -1.6); ctx.lineTo(faceX + py * 0.8, 2.2);
      ctx.closePath(); ctx.fill();
      ctx.restore();
      ctx.restore();
    }
  });

  /* 12. CLOUD PANDA — Gấu Trúc Mây */
  Reg.register({
    id: "cloud_panda",
    name: "Gấu Trúc Mây",
    tag: "Sương Hồng Oải Hương",
    group: "classic",
    originTheme: "lavender_mist",
    avatarView: { cx: 32, cy: 33, sc: 0.74, yaw: 0.15 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.62, ay = Math.abs(py), t = st.timeSec, op = st.opacity;
      ctx.save();
      for (var i = st.trail.length - 1; i >= 3; i -= 2) {
        var pt = st.trail[i], ratio = 1 - i / st.trail.length;
        var r = 3.2 + ratio * 6.8;
        var mg = ctx.createRadialGradient(pt.x, pt.y + 14, 1, pt.x, pt.y + 14, r);
        mg.addColorStop(0, pal.mid); mg.addColorStop(1, "rgba(181, 146, 242, 0)");
        ctx.globalAlpha = op * 0.42; ctx.fillStyle = mg;
        ctx.beginPath(); ctx.arc(pt.x, pt.y + 14, r, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();

      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 2, 44, pal.glow);

      var squish = Math.sin(t * 2.8) * 0.04;
      ctx.save();
      ctx.scale(1 + squish, 1 - squish);
      var cg = ctx.createLinearGradient(0, 4, 0, 26);
      cg.addColorStop(0, pal.core); cg.addColorStop(0.55, pal.mid); cg.addColorStop(1, pal.deep);
      ctx.fillStyle = cg;
      ctx.beginPath();
      ctx.arc(-17, 16, 10, 0, Math.PI * 2); ctx.arc(-6, 13, 12.5, 0, Math.PI * 2);
      ctx.arc(8, 13, 12.5, 0, Math.PI * 2); ctx.arc(18, 16, 9.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      var bg = ctx.createRadialGradient(py * 2, 2, 2, 0, 5, 16);
      bg.addColorStop(0, "#ffffff"); bg.addColorStop(0.75, pal.core); bg.addColorStop(1, pal.mid);
      ctx.fillStyle = bg;
      ctx.beginPath(); ctx.ellipse(0, 5, 14, 11, 0, 0, Math.PI * 2); ctx.fill();

      ctx.save();
      ctx.rotate(st.headTilt);
      var earBob = expr === "sleep" ? 0 : Math.sin(t * 3.0) * 1.0;
      ctx.fillStyle = pal.patch;
      ctx.beginPath();
      ctx.arc(-13 - py * 2.8, -17 + earBob * 0.5, 6.0, 0, Math.PI * 2);
      ctx.arc(13 - py * 2.8, -17 - earBob * 0.5, 6.0, 0, Math.PI * 2);
      ctx.fill();

      var hg = ctx.createRadialGradient(-2 + py * 3.5, -11, 2, 0, -7, 18);
      hg.addColorStop(0, "#ffffff"); hg.addColorStop(0.72, pal.core); hg.addColorStop(1, pal.mid);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.ellipse(0, -7, 17.5, 14.5, 0, 0, Math.PI * 2); ctx.fill();

      var faceX = py * 5.0;
      var lSp = 6.7 * (1 - Math.max(0, py) * 0.22), rSp = 6.7 * (1 - Math.max(0, -py) * 0.22);
      var lx = faceX - lSp, rx = faceX + rSp;
      var lS = 1 - Math.max(0, py) * 0.20, rS = 1 - Math.max(0, -py) * 0.20;

      ctx.fillStyle = pal.patch; ctx.globalAlpha = op * 0.90;
      ctx.beginPath();
      ctx.ellipse(lx, -6.5, 5.1 * lS, 4.0, -0.22, 0, Math.PI * 2);
      ctx.ellipse(rx, -6.5, 5.1 * rS, 4.0, 0.22, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = op;

      ctx.strokeStyle = "#fff8fd"; ctx.lineCap = "round"; ctx.lineJoin = "round";
      if (expr === "happy") {
        ctx.lineWidth = 1.65;
        ctx.beginPath(); ctx.arc(lx, -5.8, 2.4 * lS, Math.PI * 1.12, Math.PI * 1.88); ctx.stroke();
        ctx.beginPath(); ctx.arc(rx, -5.8, 2.4 * rS, Math.PI * 1.12, Math.PI * 1.88); ctx.stroke();
      } else if (expr === "squeezed") {
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(lx - 2.0 * lS, -7.8); ctx.lineTo(lx + 1.4 * lS, -6.4); ctx.lineTo(lx - 2.0 * lS, -5.0);
        ctx.moveTo(rx + 2.0 * rS, -7.8); ctx.lineTo(rx - 1.4 * rS, -6.4); ctx.lineTo(rx + 2.0 * rS, -5.0);
        ctx.stroke();
      } else if (expr === "sleep") {
        ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.arc(lx, -7.0, 2.2 * lS, 0.2, Math.PI - 0.2); ctx.stroke();
        ctx.beginPath(); ctx.arc(rx, -7.0, 2.2 * rS, 0.2, Math.PI - 0.2); ctx.stroke();
      } else if (expr === "dizzy") {
        ctx.lineWidth = 1.35;
        var pSpin = (Date.now() * 0.009) % (Math.PI * 2);
        var pEyes = [{ x: lx, s: lS, dir: 1 }, { x: rx, s: rS, dir: -1 }];
        for (var pd = 0; pd < 2; pd++) {
          ctx.beginPath();
          for (var pk = 0; pk <= 16; pk++) {
            var pf = pk / 16, pa = pSpin * pEyes[pd].dir + pf * Math.PI * 3.0 * pEyes[pd].dir, pr = pf * 2.7;
            var px2 = pEyes[pd].x + Math.cos(pa) * pr * pEyes[pd].s, py2 = -6.6 + Math.sin(pa) * pr;
            if (pk === 0) ctx.moveTo(px2, py2); else ctx.lineTo(px2, py2);
          }
          ctx.stroke();
        }
      } else if (expr === "knockout") {
        ctx.lineWidth = 1.55;
        ctx.beginPath();
        ctx.moveTo(lx - 2.0 * lS, -8.4); ctx.lineTo(lx + 2.0 * lS, -4.8);
        ctx.moveTo(lx + 2.0 * lS, -8.4); ctx.lineTo(lx - 2.0 * lS, -4.8);
        ctx.moveTo(rx - 2.0 * rS, -8.4); ctx.lineTo(rx + 2.0 * rS, -4.8);
        ctx.moveTo(rx + 2.0 * rS, -8.4); ctx.lineTo(rx - 2.0 * rS, -4.8);
        ctx.stroke();
      } else if (expr !== "blink") {
        var dotR = expr === "surprised" ? 2.1 : 1.55;
        ctx.fillStyle = "#ffffff";
        ctx.beginPath(); ctx.arc(lx + 0.7 * lS, -7.2, dotR * lS, 0, Math.PI * 2); ctx.arc(rx + 0.7 * rS, -7.2, dotR * rS, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = pal.mid;
        ctx.beginPath(); ctx.arc(lx - 0.8 * lS, -5.5, 0.8 * lS, 0, Math.PI * 2); ctx.arc(rx - 0.8 * rS, -5.5, 0.8 * rS, 0, Math.PI * 2); ctx.fill();
      }

      ctx.fillStyle = pal.blush;
      ctx.beginPath(); ctx.ellipse(lx - 4.6 * lS, -2.5, 3.0 * lS, 1.7, 0, 0, Math.PI * 2); ctx.ellipse(rx + 4.6 * rS, -2.5, 3.0 * rS, 1.7, 0, 0, Math.PI * 2); ctx.fill();

      ctx.fillStyle = pal.patch;
      ctx.beginPath(); ctx.ellipse(faceX, -3.5, 2.0, 1.3, 0, 0, Math.PI * 2); ctx.fill();

      ctx.strokeStyle = pal.patch; ctx.lineWidth = 1.25;
      if (expr === "surprised") {
        ctx.beginPath(); ctx.arc(faceX, -0.8, 1.6, 0, Math.PI * 2); ctx.fill();
      } else {
        ctx.beginPath(); ctx.moveTo(faceX - 2.4, -1.5); ctx.quadraticCurveTo(faceX - 1.1, 0, faceX, -1.4); ctx.quadraticCurveTo(faceX + 1.1, 0, faceX + 2.4, -1.5); ctx.stroke();
      }
      ctx.restore();

      var hug = expr === "sleep" ? 0 : Math.sin(t * 3.8) * 1.4, starX = py * 3.2;
      P.drawStar(ctx, starX, 6.5, 7.6 + Math.sin(t * 3.2) * 0.7, pal.accent, 0.96, Math.sin(t * 2) * 0.12);
      ctx.fillStyle = pal.patch;
      ctx.beginPath();
      ctx.ellipse(starX - 9.2 * (1 - ay * 0.1), 6 + hug, 4.7, 3.5, 0.45, 0, Math.PI * 2);
      ctx.ellipse(starX + 9.2 * (1 - ay * 0.1), 6 - hug, 4.7, 3.5, -0.45, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  });

  /* 13. STAR SHEEP — Cừu Mây Sao */
  Reg.register({
    id: "star_sheep",
    name: "Cừu Mây Sao",
    tag: "Sương Hồng Oải Hương",
    group: "classic",
    originTheme: "lavender_mist",
    avatarView: { cx: 32, cy: 33, sc: 0.80, yaw: 0.20 },
    draw: function (ctx, pal, expr, st) {
      var py = st.yaw * 0.65, ay = Math.abs(py), t = st.timeSec, op = st.opacity;
      ctx.save();
      P.applyLocalTransform(ctx, st);
      P.drawAura(ctx, 0, 0, 42, pal.glow);

      var kick = expr === "sleep" ? 0 : Math.sin(t * 4.6) * 1.8;
      ctx.fillStyle = pal.patch;
      ctx.beginPath();
      ctx.ellipse(-9, 16 + kick * 0.6, 3.4, 4.2, 0.15, 0, Math.PI * 2);
      ctx.ellipse(9, 16 - kick * 0.6, 3.4, 4.2, -0.15, 0, Math.PI * 2);
      ctx.fill();

      var flGrad = ctx.createRadialGradient(py * 2, 0, 3, 0, 4, 24);
      flGrad.addColorStop(0, "#ffffff"); flGrad.addColorStop(0.65, pal.core); flGrad.addColorStop(1, pal.mid);
      ctx.fillStyle = flGrad;
      var puffs = [
        [-14, 5, 9.5], [14, 5, 9.5], [-8, 11, 9.2], [8, 11, 9.2],
        [0, 12, 9.5], [-10, -4, 9.5], [10, -4, 9.5], [0, -8, 10.5]
      ];
      ctx.beginPath();
      for (var i = 0; i < puffs.length; i++) {
        ctx.moveTo(puffs[i][0] + puffs[i][2], puffs[i][1]);
        ctx.arc(puffs[i][0], puffs[i][1], puffs[i][2], 0, Math.PI * 2);
      }
      ctx.fill();

      ctx.save();
      ctx.rotate(st.headTilt * 0.8);
      var headX = py * 4.5, earSw = Math.sin(t * 3.0) * 0.12;
      for (var s = -1; s <= 1; s += 2) {
        ctx.save();
        ctx.translate(headX - py * 2.0 + s * (13 - ay * 2.0), -2);
        ctx.rotate(s * (0.45 + earSw));
        ctx.fillStyle = pal.mid;
        ctx.beginPath(); ctx.ellipse(s * 3, 1.5, 5.2, 3.1, 0, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }

      ctx.strokeStyle = pal.accent; ctx.lineWidth = 3.0; ctx.lineCap = "round";
      for (var h = -1; h <= 1; h += 2) {
        ctx.beginPath();
        ctx.arc(headX - py * 1.8 + h * (9.5 - ay * 1.4), -11.5, 4.2, h > 0 ? Math.PI * 0.9 : -Math.PI * 0.1, h > 0 ? Math.PI * 2.2 : Math.PI * 1.2);
        ctx.stroke();
      }

      var fg = ctx.createRadialGradient(headX, -4, 2, headX, -1, 13.5);
      fg.addColorStop(0, "#ffffff"); fg.addColorStop(1, pal.core);
      ctx.fillStyle = fg;
      ctx.beginPath(); ctx.ellipse(headX, -1, 13.0, 11.2, 0, 0, Math.PI * 2); ctx.fill();

      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(headX - 4, -10.5, 5.0, 0, Math.PI * 2);
      ctx.arc(headX + 3, -11.2, 5.5, 0, Math.PI * 2);
      ctx.arc(headX + 8, -9.2, 4.2, 0, Math.PI * 2);
      ctx.fill();

      P.drawFace25D(ctx, headX + py * 1.6, 0, 4.8, 2.7, pal, expr, py, false, op);

      var dSwing = Math.sin(t * 3.5) * 2.2;
      ctx.strokeStyle = pal.accent; ctx.lineWidth = 1.0;
      ctx.beginPath(); ctx.moveTo(headX + 10, -13); ctx.lineTo(headX + 12 + dSwing, -2); ctx.stroke();
      P.drawStar(ctx, headX + 12 + dSwing, -1, 4.4, pal.accent, 0.96, t * 1.5);
      ctx.restore();
      ctx.restore();
    }
  });
})(window);