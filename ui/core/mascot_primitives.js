(function (global) {
  "use strict";

  function easeInOutCubic(t) {
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  }

  function applyLocalTransform(ctx, state) {
    var spinAngle = 0;
    if (state.spin > 0) {
      var p = 1 - state.spin;
      spinAngle = easeInOutCubic(p) * Math.PI * 2 * state.spinDir;
    }
    ctx.translate(state.x, state.y);
    ctx.rotate(state.tilt + spinAngle);
    ctx.scale(state.squashX, state.squashY);
  }

  function drawTaperedRibbon(ctx, pts, widthFn, fillStyle) {
    var n = pts.length;
    if (n < 2) return;
    var left = [];
    var right = [];
    var lastNx = 0;
    var lastNy = -1;

    for (var i = 0; i < n; i++) {
      var pPrev = pts[i > 0 ? i - 1 : i];
      var pNext = pts[i < n - 1 ? i + 1 : i];
      var tx = pNext.x - pPrev.x;
      var ty = pNext.y - pPrev.y;
      var len = Math.hypot(tx, ty);
      var nx = lastNx;
      var ny = lastNy;
      if (len > 0.001) {
        nx = -ty / len;
        ny = tx / len;
        lastNx = nx;
        lastNy = ny;
      }
      var t = i / (n - 1);
      var hw = Math.max(0.4, widthFn(t));
      left.push({ x: pts[i].x + nx * hw, y: pts[i].y + ny * hw });
      right.push({ x: pts[i].x - nx * hw, y: pts[i].y - ny * hw });
    }

    var tail = pts[n - 1];
    var prevTail = pts[n - 2];
    var endDx = tail.x - prevTail.x;
    var endDy = tail.y - prevTail.y;
    var endLen = Math.hypot(endDx, endDy) || 1;
    var tipW = widthFn(1) * 1.15;
    var tipX = tail.x + (endDx / endLen) * tipW;
    var tipY = tail.y + (endDy / endLen) * tipW;

    ctx.beginPath();
    ctx.moveTo(left[0].x, left[0].y);
    for (var l = 1; l < n - 1; l++) {
      var lmx = (left[l].x + left[l + 1].x) * 0.5;
      var lmy = (left[l].y + left[l + 1].y) * 0.5;
      ctx.quadraticCurveTo(left[l].x, left[l].y, lmx, lmy);
    }
    ctx.lineTo(left[n - 1].x, left[n - 1].y);
    ctx.quadraticCurveTo(tipX, tipY, right[n - 1].x, right[n - 1].y);
    for (var r = n - 2; r >= 1; r--) {
      var rmx = (right[r].x + right[r - 1].x) * 0.5;
      var rmy = (right[r].y + right[r - 1].y) * 0.5;
      ctx.quadraticCurveTo(right[r].x, right[r].y, rmx, rmy);
    }
    ctx.lineTo(right[0].x, right[0].y);
    ctx.closePath();
    ctx.fillStyle = fillStyle;
    ctx.fill();
  }

  function drawStar(ctx, x, y, r, color, alpha, rot) {
    ctx.save();
    ctx.translate(x, y);
    if (rot) ctx.rotate(rot);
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

  function drawHeart(ctx, x, y, s, color, alpha) {
    ctx.save();
    ctx.translate(x, y);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(0, s * 0.35);
    ctx.bezierCurveTo(-s, -s * 0.35, -s * 0.55, -s * 1.15, 0, -s * 0.45);
    ctx.bezierCurveTo(s * 0.55, -s * 1.15, s, -s * 0.35, 0, s * 0.35);
    ctx.fill();
    ctx.restore();
  }

  function drawMusicNote(ctx, x, y, s, color, alpha) {
    ctx.save();
    ctx.translate(x, y);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.8;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.ellipse(-2, 3, s * 0.42, s * 0.3, -0.35, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.moveTo(s * 0.15, 2.2);
    ctx.lineTo(s * 0.15, -s * 0.9);
    ctx.quadraticCurveTo(s * 0.85, -s * 0.7, s * 0.65, -s * 0.15);
    ctx.stroke();
    ctx.restore();
  }

  function drawZzzGlyph(ctx, x, y, s, color, alpha) {
    ctx.save();
    ctx.translate(x, y);
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.6;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(-s * 0.5, -s * 0.5);
    ctx.lineTo(s * 0.5, -s * 0.5);
    ctx.lineTo(-s * 0.5, s * 0.5);
    ctx.lineTo(s * 0.5, s * 0.5);
    ctx.stroke();
    ctx.restore();
  }

  function drawAura(ctx, x, y, radius, color) {
    var g = ctx.createRadialGradient(x, y, 2, x, y, radius);
    var transparentEdge = (typeof color === "string" && color.indexOf("rgba") === 0)
      ? color.replace(/[\d.]+\)$/, "0)")
      : "rgba(255,255,255,0)";
    g.addColorStop(0, color);
    g.addColorStop(0.6, color.replace(/[\d.]+\)$/, "0.14)"));
    g.addColorStop(1, transparentEdge);
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fill();
  }

  function drawSakuraFlower(ctx, x, y, scale, pal) {
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(scale, scale);
    for (var p = 0; p < 5; p++) {
      ctx.rotate((Math.PI * 2) / 5);
      ctx.fillStyle = p % 2 === 0 ? pal.mid : pal.core;
      ctx.beginPath();
      ctx.ellipse(0, -3.2, 2.1, 3.1, 0, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = pal.accent;
    ctx.beginPath();
    ctx.arc(0, 0, 1.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawFace25D(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var op = opacity === undefined ? 1.0 : opacity;
    var ay = Math.abs(yYaw);
    var leftSpread = spread * (1 - Math.max(0, yYaw) * 0.22);
    var rightSpread = spread * (1 - Math.max(0, -yYaw) * 0.22);
    var lx = cx - leftSpread;
    var rx = cx + rightSpread;
    var lScale = 1 - Math.max(0, yYaw) * 0.20;
    var rScale = 1 - Math.max(0, -yYaw) * 0.20;

    ctx.fillStyle = pal.blush;
    ctx.beginPath();
    ctx.ellipse(lx - 3.5 * lScale, cy + 3.4, 3.3 * lScale, 1.85, 0, 0, Math.PI * 2);
    ctx.ellipse(rx + 3.5 * rScale, cy + 3.4, 3.3 * rScale, 1.85, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = pal.eye;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    if (expr === "happy") {
      ctx.lineWidth = 1.75;
      ctx.beginPath();
      ctx.arc(lx, cy + 1.1, eyeR * 0.9 * lScale, Math.PI * 1.12, Math.PI * 1.88);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(rx, cy + 1.1, eyeR * 0.9 * rScale, Math.PI * 1.12, Math.PI * 1.88);
      ctx.stroke();
    } else if (expr === "squeezed") {
      ctx.lineWidth = 1.7;
      ctx.beginPath();
      ctx.moveTo(lx - eyeR * 0.85 * lScale, cy - 1.6);
      ctx.lineTo(lx + eyeR * 0.55 * lScale, cy + 0.3);
      ctx.lineTo(lx - eyeR * 0.85 * lScale, cy + 2.2);
      ctx.moveTo(rx + eyeR * 0.85 * rScale, cy - 1.6);
      ctx.lineTo(rx - eyeR * 0.55 * rScale, cy + 0.3);
      ctx.lineTo(rx + eyeR * 0.85 * rScale, cy + 2.2);
      ctx.stroke();
    } else if (expr === "sleep") {
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.arc(lx, cy - 0.5, eyeR * 0.85 * lScale, 0.22, Math.PI - 0.22);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(rx, cy - 0.5, eyeR * 0.85 * rScale, 0.22, Math.PI - 0.22);
      ctx.stroke();
    } else if (expr === "dizzy") {
      var spinT = (Date.now() * 0.009) % (Math.PI * 2);
      var dEyes = [{ x: lx, s: lScale, dir: 1 }, { x: rx, s: rScale, dir: -1 }];
      ctx.lineWidth = 1.45;
      for (var d = 0; d < 2; d++) {
        var dex = dEyes[d].x;
        var des = dEyes[d].s;
        var ddir = dEyes[d].dir;
        var maxR = eyeR * 1.18;
        ctx.beginPath();
        for (var k = 0; k <= 20; k++) {
          var frac = k / 20;
          var ang = spinT * ddir + frac * Math.PI * 3.4 * ddir;
          var rad = frac * maxR;
          var px = dex + Math.cos(ang) * rad * des;
          var py = cy + Math.sin(ang) * rad;
          if (k === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.stroke();
      }
    } else if (expr === "knockout") {
      ctx.lineWidth = 1.75;
      var kxL = eyeR * 0.88 * lScale;
      var kxR = eyeR * 0.88 * rScale;
      var ky = eyeR * 0.88;
      ctx.beginPath();
      ctx.moveTo(lx - kxL, cy - ky); ctx.lineTo(lx + kxL, cy + ky);
      ctx.moveTo(lx + kxL, cy - ky); ctx.lineTo(lx - kxL, cy + ky);
      ctx.moveTo(rx - kxR, cy - ky); ctx.lineTo(rx + kxR, cy + ky);
      ctx.moveTo(rx + kxR, cy - ky); ctx.lineTo(rx - kxR, cy + ky);
      ctx.stroke();
    } else if (expr === "blink") {
      ctx.lineWidth = 1.55;
      ctx.beginPath();
      ctx.moveTo(lx - eyeR * lScale, cy + 0.4);
      ctx.quadraticCurveTo(lx, cy + 2.0, lx + eyeR * lScale, cy + 0.4);
      ctx.moveTo(rx - eyeR * rScale, cy + 0.4);
      ctx.quadraticCurveTo(rx, cy + 2.0, rx + eyeR * rScale, cy + 0.4);
      ctx.stroke();
    } else {
      var mult = expr === "surprised" ? 1.18 : 1.0;
      var eyes = [{ x: lx, s: lScale }, { x: rx, s: rScale }];
      for (var i = 0; i < 2; i++) {
        var ex = eyes[i].x;
        var es = eyes[i].s;
        var er = eyeR * mult;
        var eg = ctx.createRadialGradient(ex, cy + 1, 0.4, ex, cy, er * 1.25);
        eg.addColorStop(0, pal.mid);
        eg.addColorStop(0.55, pal.eye);
        eg.addColorStop(1, pal.eye);
        ctx.fillStyle = eg;
        ctx.beginPath();
        ctx.ellipse(ex, cy, er * 0.92 * es, er * 1.08, 0, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(ex + 0.9 * es, cy - 1.2 * mult, er * 0.42 * es, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = op * 0.8;
        ctx.beginPath();
        ctx.arc(ex - 0.8 * es, cy + 1.3 * mult, er * 0.2 * es, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = op;
      }
    }

    if (hideMouth) return;
    var mx = cx + yYaw * 0.8;
    ctx.strokeStyle = pal.eye;
    ctx.lineWidth = 1.25;
    if (expr === "surprised") {
      ctx.fillStyle = pal.eye;
      ctx.beginPath();
      ctx.ellipse(mx, cy + 4.5, 1.5, 1.9, 0, 0, Math.PI * 2);
      ctx.fill();
    } else if (expr === "happy" || expr === "squeezed") {
      ctx.beginPath();
      ctx.arc(mx, cy + 3.4, 2.4 * (1 - ay * 0.1), 0.15, Math.PI - 0.15);
      ctx.stroke();
    } else if (expr === "dizzy" || expr === "knockout") {
      ctx.beginPath();
      ctx.moveTo(mx - 3.2, cy + 4.3);
      ctx.quadraticCurveTo(mx - 1.6, cy + 2.9, mx, cy + 4.3);
      ctx.quadraticCurveTo(mx + 1.6, cy + 5.7, mx + 3.2, cy + 4.3);
      ctx.stroke();
    } else if (expr === "sleep") {
      ctx.beginPath();
      ctx.arc(mx, cy + 4.2, 1.3, 0.1, Math.PI - 0.1);
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.moveTo(mx - 2.3, cy + 3.9);
      ctx.quadraticCurveTo(mx - 1.0, cy + 5.1, mx, cy + 4.0);
      ctx.quadraticCurveTo(mx + 1.0, cy + 5.1, mx + 2.3, cy + 3.9);
      ctx.stroke();
    }
  }

  function drawWing25D(ctx, side, yYaw, flap, fillStyle, len, wide, shoulderX, shoulderY) {
    var ay = Math.abs(yYaw);
    var baseAng = side * (1 - ay * 0.70) * 1.06 - yYaw * 0.96;
    var flapDir = side * (1 - ay) - yYaw * 0.88;
    var ang = baseAng + flap * flapDir * 0.42;

    ctx.save();
    ctx.translate(shoulderX, shoulderY);
    ctx.rotate(ang);
    ctx.fillStyle = fillStyle;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.bezierCurveTo(-wide, -len * 0.42, -wide * 0.85, -len * 0.96, 0, -len);
    ctx.bezierCurveTo(wide * 0.85, -len * 0.96, wide, -len * 0.42, 0, 0);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  /* ==================== ELEMENTAL & ZODIAC PARTICLE PRIMITIVES ==================== */
  function drawBubble(ctx, x, y, r, alpha) {
    var rad = Math.max(1.2, r);
    ctx.save();
    ctx.globalAlpha = alpha;
    var g = ctx.createRadialGradient(x - rad * 0.32, y - rad * 0.32, rad * 0.1, x, y, rad);
    g.addColorStop(0, "rgba(255, 255, 255, 0.92)");
    g.addColorStop(0.55, "rgba(148, 232, 255, 0.36)");
    g.addColorStop(1, "rgba(186, 166, 255, 0.55)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(x, y, rad, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(235, 252, 255, 0.85)";
    ctx.lineWidth = 0.95;
    ctx.stroke();
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.arc(x - rad * 0.34, y - rad * 0.34, Math.max(0.5, rad * 0.24), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawWaterDrop(ctx, x, y, r, color, alpha, rot) {
    var rad = Math.max(1.2, r);
    ctx.save();
    ctx.translate(x, y);
    if (rot) ctx.rotate(rot);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(0, -rad * 1.45);
    ctx.bezierCurveTo(rad * 0.95, -rad * 0.15, rad * 0.95, rad * 1.05, 0, rad * 1.05);
    ctx.bezierCurveTo(-rad * 0.95, rad * 1.05, -rad * 0.95, -rad * 0.15, 0, -rad * 1.45);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "rgba(255, 255, 255, 0.72)";
    ctx.beginPath();
    ctx.ellipse(-rad * 0.25, rad * 0.15, rad * 0.2, rad * 0.38, -0.25, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawCrescent(ctx, x, y, r, color, alpha, rot) {
    var rad = Math.max(1.5, r);
    ctx.save();
    ctx.translate(x, y);
    if (rot) ctx.rotate(rot);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(0, 0, rad, 0.45, Math.PI * 1.92);
    ctx.arc(rad * 0.42, -rad * 0.18, rad * 0.82, Math.PI * 1.82, 0.56, true);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function drawLightningBolt(ctx, x, y, len, color, alpha, rot) {
    var s = Math.max(3.5, len);
    ctx.save();
    ctx.translate(x, y);
    if (rot) ctx.rotate(rot);
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.9;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(-s * 0.52, -s * 0.22);
    ctx.lineTo(-s * 0.08, -s * 0.04);
    ctx.lineTo(-s * 0.18, s * 0.16);
    ctx.lineTo(s * 0.52, s * 0.24);
    ctx.stroke();

    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 0.85;
    ctx.stroke();
    ctx.restore();
  }

  function drawPlasmaOrb(ctx, x, y, r, alpha) {
    var rad = Math.max(1.6, r);
    ctx.save();
    ctx.globalAlpha = alpha;
    drawAura(ctx, x, y, rad * 2.4, "rgba(176, 134, 255, 0.55)");
    var g = ctx.createRadialGradient(x, y, rad * 0.1, x, y, rad);
    g.addColorStop(0, "#ffffff");
    g.addColorStop(0.45, "#d8b4ff");
    g.addColorStop(1, "#7a58e6");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(x, y, rad, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = "rgba(184, 242, 255, 0.85)";
    ctx.lineWidth = 0.85;
    ctx.beginPath();
    ctx.ellipse(x, y, rad * 1.45, rad * 0.52, 0.45, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }

  function drawMiniSun(ctx, x, y, r, color, alpha, rot) {
    var rad = Math.max(1.6, r);
    ctx.save();
    ctx.translate(x, y);
    if (rot) ctx.rotate(rot);
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.15;
    ctx.lineCap = "round";
    for (var i = 0; i < 8; i++) {
      var a = (Math.PI * 2 * i) / 8;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * (rad * 0.95), Math.sin(a) * (rad * 0.95));
      ctx.lineTo(Math.cos(a) * (rad * 1.45), Math.sin(a) * (rad * 1.45));
      ctx.stroke();
    }
    var sg = ctx.createRadialGradient(0, 0, 0.4, 0, 0, rad);
    sg.addColorStop(0, "#ffffff");
    sg.addColorStop(0.65, color);
    sg.addColorStop(1, "#f59e0b");
    ctx.fillStyle = sg;
    ctx.beginPath();
    ctx.arc(0, 0, rad * 0.82, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawFeather(ctx, x, y, len, color, alpha, rot) {
    var s = Math.max(3.5, len);
    ctx.save();
    ctx.translate(x, y);
    if (rot) ctx.rotate(rot);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(-s * 0.65, 0);
    ctx.quadraticCurveTo(0, -s * 0.42, s * 0.68, 0);
    ctx.quadraticCurveTo(0, s * 0.36, -s * 0.65, 0);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = "rgba(255,255,255,0.75)";
    ctx.lineWidth = 0.7;
    ctx.beginPath();
    ctx.moveTo(-s * 0.55, 0);
    ctx.lineTo(s * 0.55, 0);
    ctx.stroke();
    ctx.restore();
  }

  function drawShockwaveRing(ctx, x, y, r, color, alpha, style) {
    var rad = Math.max(2, r);
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = color;
    ctx.lineWidth = style === "electro" ? 1.8 : 1.5;
    if (style === "electro") {
      ctx.beginPath();
      var segs = 14;
      for (var i = 0; i <= segs; i++) {
        var a = (Math.PI * 2 * i) / segs;
        var jit = (i % 2 === 0 ? 1.07 : 0.93) * rad;
        var px = x + Math.cos(a) * jit;
        var py = y + Math.sin(a) * jit;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
    } else if (style === "water_moon" || style === "water") {
      ctx.beginPath();
      ctx.arc(x, y, rad, 0, Math.PI * 2);
      ctx.stroke();
      ctx.globalAlpha = alpha * 0.55;
      ctx.lineWidth = 1.0;
      ctx.beginPath();
      ctx.arc(x, y, rad * 0.72, 0, Math.PI * 2);
      ctx.stroke();
    } else if (style === "fire") {
      ctx.beginPath();
      ctx.arc(x, y, rad, 0, Math.PI * 2);
      ctx.stroke();
      ctx.globalAlpha = alpha * 0.45;
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.arc(x, y, Math.max(1.5, rad * 0.82), 0, Math.PI * 2);
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.arc(x, y, rad, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawSleepBubble(ctx, x, y, r, alpha) {
    var rad = Math.max(1.4, r);
    ctx.save();
    ctx.globalAlpha = alpha;
    var g = ctx.createRadialGradient(x - rad * 0.3, y - rad * 0.3, rad * 0.1, x, y, rad);
    g.addColorStop(0, "rgba(255, 255, 255, 0.92)");
    g.addColorStop(0.58, "rgba(190, 236, 255, 0.34)");
    g.addColorStop(1, "rgba(218, 206, 255, 0.52)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(x, y, rad, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(240, 250, 255, 0.82)";
    ctx.lineWidth = 0.9;
    ctx.stroke();
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.arc(x - rad * 0.34, y - rad * 0.34, Math.max(0.55, rad * 0.25), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawOrganicFlame(ctx, x, y, r, alpha, rot) {
    var s = Math.max(2.2, r);
    ctx.save();
    ctx.translate(x, y);
    if (rot) ctx.rotate(rot);
    ctx.globalAlpha = alpha;
    var g = ctx.createLinearGradient(0, -s * 1.6, 0, s * 0.9);
    g.addColorStop(0, "#fff5b8");
    g.addColorStop(0.45, "#ff9e44");
    g.addColorStop(1, "#ff4d3d");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.moveTo(0, s * 0.9);
    ctx.bezierCurveTo(-s * 0.95, s * 0.72, -s * 0.92, -s * 0.35, -s * 0.15, -s * 0.95);
    ctx.quadraticCurveTo(s * 0.22, -s * 1.45, s * 0.12, -s * 1.65);
    ctx.bezierCurveTo(s * 0.75, -s * 0.95, s * 1.0, s * 0.65, 0, s * 0.9);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = "rgba(255, 252, 224, 0.85)";
    ctx.beginPath();
    ctx.moveTo(0, s * 0.58);
    ctx.bezierCurveTo(-s * 0.42, s * 0.45, -s * 0.38, -s * 0.18, 0.04 * s, -s * 0.68);
    ctx.bezierCurveTo(s * 0.4, -s * 0.15, s * 0.44, s * 0.45, 0, s * 0.58);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function drawGlowingEmber(ctx, x, y, r, color, alpha) {
    var rad = Math.max(1.2, r);
    ctx.save();
    ctx.globalAlpha = alpha;
    drawAura(ctx, x, y, rad * 2.6, "rgba(255, 168, 76, 0.52)");
    ctx.fillStyle = color || "#ffe99e";
    ctx.beginPath();
    ctx.arc(x, y, rad, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.arc(x, y, rad * 0.46, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawBonkImpact(ctx, x, y, progress) {
    var p = Math.max(0, Math.min(1, progress));
    var alpha = 1 - p * p;
    if (alpha <= 0.02) return;
    ctx.save();
    ctx.translate(x, y);
    ctx.globalAlpha = alpha;

    var coreR = 7 + p * 14;
    var g = ctx.createRadialGradient(0, 0, 1, 0, 0, coreR);
    g.addColorStop(0, "#ffffff");
    g.addColorStop(0.45, "#ffe478");
    g.addColorStop(1, "rgba(255, 138, 76, 0)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(0, 0, coreR, 0, Math.PI * 2);
    ctx.fill();

    var spikes = 7;
    ctx.strokeStyle = "#fff4b8";
    ctx.lineCap = "round";
    for (var i = 0; i < spikes; i++) {
      var a = (Math.PI * 2 * i) / spikes + 0.25;
      var inner = 5 + p * 10;
      var outer = inner + (i % 2 === 0 ? 11 : 7) * (1 - p * 0.45);
      ctx.lineWidth = i % 2 === 0 ? 2.2 : 1.5;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
      ctx.lineTo(Math.cos(a) * outer, Math.sin(a) * outer);
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawDizzyHalo(ctx, cx, cy, t, alpha, spreadMul) {
    var al = Math.max(0, Math.min(1, alpha));
    if (al <= 0.02) return;
    var sp = spreadMul || 1.0;
    var rx = 21 * sp;
    var ry = 6.8 * sp;

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(Math.sin(t * 7.5) * 0.14);

    ctx.globalAlpha = al * 0.42;
    ctx.strokeStyle = "#ffe896";
    ctx.lineWidth = 1.25;
    ctx.setLineDash([4, 4]);
    ctx.lineDashOffset = -t * 28;
    ctx.beginPath();
    ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);

    var count = 4;
    var items = [];
    for (var i = 0; i < count; i++) {
      var ang = t * 5.6 + (Math.PI * 2 * i) / count;
      var sx = Math.cos(ang) * rx;
      var sy = Math.sin(ang) * ry;
      var depth = (Math.sin(ang) + 1) * 0.5;
      items.push({ x: sx, y: sy, depth: depth, idx: i });
    }
    items.sort(function (a, b) { return a.depth - b.depth; });

    for (var j = 0; j < items.length; j++) {
      var it = items[j];
      var r = (3.4 + it.depth * 2.6) * (it.idx % 2 === 0 ? 1.08 : 0.86);
      var col = it.idx % 2 === 0 ? "#ffe46b" : "#fff7c8";
      var starAlpha = al * (0.45 + it.depth * 0.55);
      drawAura(ctx, it.x, it.y, r * 1.9, "rgba(255, 224, 102, " + (starAlpha * 0.45).toFixed(2) + ")");
      drawStar(ctx, it.x, it.y, r, col, starAlpha, t * 4.5 + it.idx);
    }
    ctx.restore();
  }

  function drawNauseaTint(ctx, cx, cy, r, alpha) {
    if (alpha <= 0.02) return;
    ctx.save();
    ctx.globalAlpha = alpha;
    var g = ctx.createRadialGradient(cx, cy - 3, 2, cx, cy, r);
    g.addColorStop(0.0, "rgba(136, 236, 168, 0.58)");
    g.addColorStop(0.65, "rgba(116, 214, 152, 0.24)");
    g.addColorStop(1.0, "rgba(116, 214, 152, 0)");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawOrbitSpiral(ctx, cx, cy, t, alpha, color) {
    if (alpha <= 0.02) return;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(t * 3.8);
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = color || "#ffe896";
    ctx.lineCap = "round";
    for (var arm = 0; arm < 2; arm++) {
      ctx.save();
      ctx.rotate(arm * Math.PI);
      ctx.lineWidth = arm === 0 ? 1.8 : 1.3;
      ctx.beginPath();
      for (var i = 0; i <= 22; i++) {
        var frac = i / 22;
        var ang = frac * Math.PI * 2.2;
        var rad = 10 + frac * 22;
        var px = Math.cos(ang) * rad;
        var py = Math.sin(ang) * rad * 0.62;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
  }

  function drawGhostSoul(ctx, x, y, t, alpha, pal) {
    if (alpha <= 0.02) return;
    ctx.save();
    ctx.translate(x, y);
    ctx.globalAlpha = alpha;
    var tailWig = Math.sin(t * 10) * 2.0;

    drawAura(ctx, 0, 0, 14, "rgba(216, 246, 255, 0.45)");

    var g = ctx.createRadialGradient(-2, -3, 1, 0, 0, 10);
    g.addColorStop(0.0, "#ffffff");
    g.addColorStop(0.65, "rgba(220, 248, 255, 0.88)");
    g.addColorStop(1.0, (pal && pal.mid) || "#9ef0ff");
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.moveTo(0, -8.5);
    ctx.bezierCurveTo(7.2, -8.5, 8.2, -1, 6.2, 4.5);
    ctx.quadraticCurveTo(3.5, 9.0, tailWig, 11.5);
    ctx.quadraticCurveTo(-3.5, 9.0, -6.2, 4.5);
    ctx.bezierCurveTo(-8.2, -1, -7.2, -8.5, 0, -8.5);
    ctx.closePath();
    ctx.fill();

    ctx.fillStyle = (pal && pal.eye) || "#24345c";
    ctx.beginPath();
    ctx.arc(-2.5, -1.5, 1.15, 0, Math.PI * 2);
    ctx.arc(2.5, -1.5, 1.15, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(0, 1.6, 1.3, 1.6, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawWallContactShadow(ctx, x, y, angle, alpha) {
    var al = Math.max(0, Math.min(1, alpha));
    if (al <= 0.02) return;
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(angle || 0);

    /* Bóng tiếp xúc mỏng sát mép vách tạo cảm giác có trọng lượng trên cả nền trắng & tối */
    ctx.globalAlpha = al * 0.24;
    ctx.fillStyle = "#22263d";
    ctx.beginPath();
    ctx.ellipse(-1.2, 0, 3.0, 18.5, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.globalAlpha = al * 0.14;
    ctx.fillStyle = "#181c30";
    ctx.beginPath();
    ctx.ellipse(0.5, 0, 5.2, 22.0, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawWallImpactCushion(ctx, x, y, angle, progress, color) {
    var p = Math.max(0, Math.min(1, progress));
    var al = 1 - p * p;
    if (al <= 0.02) return;
    var tint = color || "#f5c8ff";

    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(angle || 0);
    ctx.lineCap = "round";

    /* Dải nén mềm áp dọc mép tường (tỏa ngang, không đâm vào mặt pet) */
    ctx.globalAlpha = al * 0.22;
    ctx.fillStyle = "#2a2e48";
    ctx.beginPath();
    ctx.ellipse(0.8, 0, 3.8 * (1 - p * 0.3), 15.5 + p * 9.5, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.globalAlpha = al * 0.68;
    ctx.fillStyle = tint;
    ctx.beginPath();
    ctx.ellipse(1.2, 0, 2.5 * (1 - p * 0.35), 13.0 + p * 8.5, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.globalAlpha = al * 0.85;
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.ellipse(0.8, 0, 1.2 * (1 - p * 0.4), 8.5 + p * 5.0, 0, 0, Math.PI * 2);
    ctx.fill();

    /* 4 tia xung lực mảnh hướng ra 2 bên rìa thân pet */
    var tickAngles = [-1.38, -1.10, 1.10, 1.38];
    for (var i = 0; i < tickAngles.length; i++) {
      var a = tickAngles[i];
      var r0 = 13 + p * 7.5;
      var r1 = r0 + (i === 0 || i === 3 ? 7.8 : 5.4) * (1 - p * 0.35);
      var x0 = Math.cos(a) * r0;
      var y0 = Math.sin(a) * r0;
      var x1 = Math.cos(a) * r1;
      var y1 = Math.sin(a) * r1;

      ctx.globalAlpha = al * 0.24;
      ctx.strokeStyle = "#2a2e48";
      ctx.lineWidth = 2.6 * (1 - p * 0.4);
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();

      ctx.globalAlpha = al * 0.86;
      ctx.strokeStyle = tint;
      ctx.lineWidth = 1.45 * (1 - p * 0.4);
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
    }

    /* 2 cụm bụi khói mềm tản sang 2 bên vách khi thân pet ép bẹp */
    for (var s = -1; s <= 1; s += 2) {
      var dy = s * (15 + p * 12.5);
      var dx = 2.4 + p * 5.0;
      var rad = (3.4 + p * 2.1) * (1 - p * 0.28);

      ctx.globalAlpha = al * 0.16;
      ctx.fillStyle = "#2a2e48";
      ctx.beginPath();
      ctx.arc(dx, dy, rad + 0.8, 0, Math.PI * 2);
      ctx.fill();

      ctx.globalAlpha = al * 0.62;
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(dx, dy, rad, 0, Math.PI * 2);
      ctx.arc(dx + 2.2, dy - s * 3.4, rad * 0.68, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawGlassCrack(ctx, x, y, angle, alpha, color) {
    drawWallImpactCushion(ctx, x, y, angle, 1 - Math.max(0, Math.min(1, alpha)), color);
  }

  function drawCartoonBump(ctx, x, y, t, alpha) {
    if (alpha <= 0.02) return;
    var throb = 1.0 + Math.sin(t * 16) * 0.15;
    ctx.save();
    ctx.translate(x, y);
    ctx.globalAlpha = alpha;

    drawAura(ctx, 0, -1, 14 * throb, "rgba(255, 110, 148, " + (alpha * 0.48).toFixed(2) + ")");

    ctx.save();
    ctx.scale(throb, throb);
    var bg = ctx.createRadialGradient(-2.4, -3.2, 1, 0, 0, 9.8);
    bg.addColorStop(0.0, "#ffe4ea");
    bg.addColorStop(0.45, "#ff688c");
    bg.addColorStop(1.0, "#c82352");
    ctx.fillStyle = bg;
    ctx.beginPath();
    ctx.ellipse(0, 0, 7.8, 6.8, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "rgba(120, 24, 56, 0.35)";
    ctx.lineWidth = 0.9;
    ctx.stroke();
    ctx.fillStyle = "rgba(255, 255, 255, 0.84)";
    ctx.beginPath();
    ctx.ellipse(-2.6, -2.4, 2.4, 1.3, -0.35, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    for (var i = 0; i < 3; i++) {
      var sp = (t * 1.5 + i * 0.33) % 1;
      var sx = Math.sin(sp * Math.PI * 2 + i * 1.4) * 4.8;
      var sy = -8.0 - sp * 20.0;
      var sr = 2.6 + sp * 4.2;

      ctx.fillStyle = "rgba(42, 46, 72, " + ((1 - sp) * 0.16 * alpha).toFixed(2) + ")";
      ctx.beginPath();
      ctx.arc(sx, sy, sr + 0.7, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = "rgba(255, 246, 250, " + ((1 - sp) * 0.76 * alpha).toFixed(2) + ")";
      ctx.beginPath();
      ctx.arc(sx, sy, sr, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawElasticWallWave(ctx, cx, cy, wallSide, progress, color) {
    var p = Math.max(0, Math.min(1, progress));
    var al = 1 - p * p;
    if (al <= 0.02) return;
    var tint = color || "#f5c8ff";

    ctx.save();
    ctx.translate(cx, cy);
    var ox = wallSide === "left" ? -18 : (wallSide === "right" ? 18 : 0);
    var oy = wallSide === "top" ? -16 : (wallSide === "bottom" ? 16 : 0);
    ctx.translate(ox, oy);
    if (wallSide === "right") ctx.rotate(Math.PI);
    else if (wallSide === "top") ctx.rotate(Math.PI * 0.5);
    else if (wallSide === "bottom") ctx.rotate(-Math.PI * 0.5);

    ctx.lineCap = "round";
    for (var ring = 0; ring < 2; ring++) {
      var r = 12 + p * 23 + ring * 7;

      /* Nét đệm mềm giúp vòng sóng đọc rõ cả trên nền trắng */
      ctx.strokeStyle = "#2a2e48";
      ctx.lineWidth = (ring === 0 ? 3.2 : 2.3) * (1 - p * 0.45);
      ctx.globalAlpha = al * (ring === 0 ? 0.22 : 0.14);
      ctx.beginPath();
      ctx.arc(0, 0, r, -Math.PI * 0.38, Math.PI * 0.38);
      ctx.stroke();

      ctx.strokeStyle = ring === 0 ? "#ffffff" : tint;
      ctx.lineWidth = (ring === 0 ? 2.0 : 1.4) * (1 - p * 0.45);
      ctx.globalAlpha = al * (ring === 0 ? 0.86 : 0.68);
      ctx.beginPath();
      ctx.arc(0, 0, r, -Math.PI * 0.38, Math.PI * 0.38);
      ctx.stroke();
    }
    ctx.restore();
  }

  global.MascotPrimitives = {
    easeInOutCubic: easeInOutCubic,
    applyLocalTransform: applyLocalTransform,
    drawTaperedRibbon: drawTaperedRibbon,
    drawStar: drawStar,
    drawHeart: drawHeart,
    drawMusicNote: drawMusicNote,
    drawZzzGlyph: drawZzzGlyph,
    drawAura: drawAura,
    drawSakuraFlower: drawSakuraFlower,
    drawFace25D: drawFace25D,
    drawWing25D: drawWing25D,
    drawBubble: drawBubble,
    drawWaterDrop: drawWaterDrop,
    drawCrescent: drawCrescent,
    drawLightningBolt: drawLightningBolt,
    drawPlasmaOrb: drawPlasmaOrb,
    drawMiniSun: drawMiniSun,
    drawFeather: drawFeather,
    drawShockwaveRing: drawShockwaveRing,
    drawSleepBubble: drawSleepBubble,
    drawOrganicFlame: drawOrganicFlame,
    drawGlowingEmber: drawGlowingEmber,
    drawBonkImpact: drawBonkImpact,
    drawDizzyHalo: drawDizzyHalo,
    drawNauseaTint: drawNauseaTint,
    drawOrbitSpiral: drawOrbitSpiral,
    drawGhostSoul: drawGhostSoul,
    drawWallContactShadow: drawWallContactShadow,
    drawWallImpactCushion: drawWallImpactCushion,
    drawGlassCrack: drawGlassCrack,
    drawCartoonBump: drawCartoonBump,
    drawElasticWallWave: drawElasticWallWave
  };
})(window);