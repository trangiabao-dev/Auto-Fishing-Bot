(function (global) {
  "use strict";

  var SPIN_TYPES = ["spin_wave", "spin_orbit", "spin_soul"];
  var WALL_TYPES = ["wall_splat", "wall_bump", "wall_pinball"];

  var DURATIONS = {
    spin_wave: 2.40,
    spin_orbit: 2.30,
    spin_soul: 2.50,
    wall_splat: 2.10,
    wall_bump: 2.20,
    wall_pinball: 2.25
  };

  function clamp(v, lo, hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  function easeOutCubic(t) {
    var u = 1 - clamp(t, 0, 1);
    return 1 - u * u * u;
  }

  /* Shuffle-bag xoay vòng ngẫu nhiên đảm bảo không lặp lại cùng 1 kiểu liên tiếp */
  function createShuffleBag(source) {
    var bag = [];
    var last = "";
    return {
      next: function () {
        if (!bag.length) {
          bag = source.slice();
          for (var i = bag.length - 1; i > 0; i--) {
            var j = Math.floor(Math.random() * (i + 1));
            var tmp = bag[i];
            bag[i] = bag[j];
            bag[j] = tmp;
          }
          if (bag.length > 1 && bag[bag.length - 1] === last) {
            var sw = bag[0];
            bag[0] = bag[bag.length - 1];
            bag[bag.length - 1] = sw;
          }
        }
        last = bag.pop();
        return last;
      }
    };
  }

  var spinBag = createShuffleBag(SPIN_TYPES);
  var wallBag = createShuffleBag(WALL_TYPES);

  function isSpinType(type) {
    return SPIN_TYPES.indexOf(type) !== -1;
  }

  function isWallType(type) {
    return WALL_TYPES.indexOf(type) !== -1;
  }

  function isDizzyType(type) {
    return isSpinType(type) || isWallType(type);
  }

  function getDuration(type) {
    return DURATIONS[type] || 2.2;
  }

  /* Bộ đo tích lũy chóng mặt khi kéo nhanh hoặc quay vòng tròn liên tục */
  function createSpinTracker() {
    var meter = 0;
    var hasPrev = false;
    var prevX = 0;
    var prevY = 0;
    var prevT = 0;
    var hasAng = false;
    var prevAng = 0;

    return {
      reset: function () {
        meter = 0;
        hasPrev = false;
        hasAng = false;
      },
      decay: function (dt) {
        meter = Math.max(0, meter - Math.max(0, dt) * 28);
      },
      push: function (x, y, nowSec, dpiScale) {
        var dpi = Math.max(0.75, dpiScale || 1.0);
        if (!hasPrev) {
          hasPrev = true;
          prevX = x;
          prevY = y;
          prevT = nowSec;
          hasAng = false;
          return meter;
        }
        var dt = clamp(nowSec - prevT, 0.004, 0.20);
        prevT = nowSec;
        meter = Math.max(0, meter - dt * 26);

        var dx = (x - prevX) / dpi;
        var dy = (y - prevY) / dpi;
        prevX = x;
        prevY = y;

        var ds = Math.hypot(dx, dy);
        if (ds < 3.0) return meter;

        var spd = ds / dt;
        if (spd > 520) {
          meter += Math.min(18, (spd - 520) * 0.014);
        }

        var ang = Math.atan2(dy, dx);
        if (hasAng) {
          var dAng = ang - prevAng;
          while (dAng > Math.PI) dAng -= Math.PI * 2;
          while (dAng < -Math.PI) dAng += Math.PI * 2;
          if (Math.abs(dAng) > 0.22 && spd > 230) {
            meter += Math.min(22, Math.abs(dAng) * 14.5);
          }
        }
        prevAng = ang;
        hasAng = true;
        meter = clamp(meter, 0, 120);
        return meter;
      },
      getMeter: function () {
        return meter;
      }
    };
  }

  /* Tính toán tư thế & biểu cảm dùng chung cho cả canvas trong app và offscreen desktop */
  function computePose(type, t, dur, wallSide, yawDir) {
    var d = Math.max(0.5, dur || getDuration(type));
    var dir = yawDir < 0 ? -1 : 1;
    var side = wallSide || (dir >= 0 ? "right" : "left");
    var out = {
      expr: "dizzy",
      sx: 1.0,
      sy: 1.0,
      tilt: 0.0,
      headTilt: 0.0,
      rotExtra: 0.0,
      ox: 0.0,
      oy: 0.0
    };

    if (type === "spin_wave") {
      /* Kiểu A: Say Sóng Xoắn Ốc — lắc hình số 8, cuối pha thở phào */
      var mainEnd = d * 0.78;
      if (t < mainEnd) {
        var pA = t / mainEnd;
        var decA = 1.0 - pA * 0.28;
        out.ox = Math.sin(t * 7.2) * 7.5 * decA;
        out.oy = Math.sin(t * 14.4) * 3.0 * decA;
        out.tilt = Math.sin(t * 7.2) * 0.24 * decA;
        out.headTilt = Math.cos(t * 7.2) * 0.26 * decA;
        out.sx = 1.0 + Math.sin(t * 8.5) * 0.065 * decA;
        out.sy = 1.0 - Math.sin(t * 8.5) * 0.065 * decA;
        out.expr = "dizzy";
      } else {
        var rA = clamp((t - mainEnd) / (d - mainEnd), 0, 1);
        var sigh = Math.sin(rA * Math.PI);
        out.sx = 1.0 + sigh * 0.10;
        out.sy = 1.0 - sigh * 0.09;
        out.oy = sigh * 2.2;
        out.expr = rA < 0.68 ? "sleep" : "normal";
      }
      return out;
    }

    if (type === "spin_orbit") {
      /* Kiểu B: Xoay Mòng Mòng Mất Trọng Lực — lộn 360° chậm rồi lắc đầu 2 nhịp */
      var spinEnd = d * 0.74;
      if (t < spinEnd) {
        var pB = t / spinEnd;
        out.rotExtra = easeOutCubic(pB) * Math.PI * 2 * dir;
        out.oy = -Math.sin(pB * Math.PI) * 6.5;
        out.ox = Math.sin(pB * Math.PI * 2) * 4.0;
        out.sx = 1.0 + Math.sin(pB * Math.PI * 4) * 0.06;
        out.sy = 1.0 - Math.sin(pB * Math.PI * 4) * 0.06;
        out.expr = "dizzy";
      } else {
        var rB = clamp((t - spinEnd) / (d - spinEnd), 0, 1);
        var shB = Math.sin(rB * Math.PI * 4) * (1 - rB);
        out.headTilt = shB * 0.42;
        out.tilt = shB * 0.16;
        out.sx = 1.0 + Math.abs(shB) * 0.09;
        out.sy = 1.0 - Math.abs(shB) * 0.08;
        out.expr = rB < 0.55 ? "squeezed" : "normal";
      }
      return out;
    }

    if (type === "spin_soul") {
      /* Kiểu C: Rung Thạch & Hồn Lìa Khỏi Xác */
      var jEnd = d * 0.22;
      var sEnd = d * 0.74;
      if (t < jEnd) {
        var jWave = Math.sin(t * 54);
        out.sx = 1.0 + jWave * 0.16;
        out.sy = 1.0 - jWave * 0.16;
        out.ox = Math.sin(t * 62) * 3.4;
        out.expr = "squeezed";
      } else if (t < sEnd) {
        var pC = (t - jEnd) / (sEnd - jEnd);
        var limp = Math.min(1, pC * 4.2);
        out.tilt = dir * 0.60 * limp;
        out.headTilt = dir * 0.20 * limp;
        out.sx = 1.06;
        out.sy = 0.94;
        out.oy = 2.0 * limp;
        out.expr = "dizzy";
      } else {
        var rC = clamp((t - sEnd) / (d - sEnd), 0, 1);
        var hopC = Math.sin(rC * Math.PI);
        out.oy = -hopC * 8.5;
        out.sx = 1.0 - hopC * 0.14;
        out.sy = 1.0 + hopC * 0.18;
        out.tilt = dir * 0.60 * Math.max(0, 1 - rC * 3.2);
        out.expr = rC < 0.60 ? "surprised" : "normal";
      }
      return out;
    }

    if (type === "wall_splat") {
      /* Kiểu 1: Bẹp Dính Kính & Trượt Xuống */
      var stickEnd = 0.42;
      var recStart = d * 0.82;
      var isHoriz = side === "left" || side === "right";
      var hSign = side === "left" ? -1 : (side === "right" ? 1 : 0);
      var vSign = side === "top" ? -1 : (side === "bottom" ? 1 : 0);

      if (t < stickEnd) {
        if (isHoriz) {
          out.sx = 0.44;
          out.sy = 1.48;
          out.ox = hSign * 13.5;
        } else {
          out.sx = 1.48;
          out.sy = 0.46;
          out.oy = vSign * 12.0;
        }
        out.expr = "squeezed";
      } else if (t < recStart) {
        var p1 = (t - stickEnd) / (recStart - stickEnd);
        var peel = Math.min(1, p1 * 2.8);
        var dec1 = 1.0 - p1 * 0.35;
        if (isHoriz) {
          out.sx = 0.56 + (1.0 - 0.56) * easeOutCubic(peel);
          out.sy = 1.38 + (1.0 - 1.38) * easeOutCubic(peel);
          out.ox = hSign * 7.5 * (1 - peel) + Math.sin(t * 11.5) * 3.5 * dec1;
        } else {
          out.sx = 1.38 + (1.0 - 1.38) * easeOutCubic(peel);
          out.sy = 0.58 + (1.0 - 0.58) * easeOutCubic(peel);
          out.oy = vSign * 7.0 * (1 - peel) + Math.sin(t * 11.5) * 2.2 * dec1;
        }
        out.tilt = Math.sin(t * 11.5) * 0.22 * dec1;
        out.headTilt = Math.sin(t * 11.5 + 0.6) * 0.26 * dec1;
        out.expr = "dizzy";
      } else {
        var r1 = clamp((t - recStart) / (d - recStart), 0, 1);
        var sh1 = Math.sin(r1 * Math.PI * 4) * (1 - r1);
        out.headTilt = sh1 * 0.34;
        out.tilt = sh1 * 0.14;
        out.expr = r1 < 0.5 ? "squeezed" : "normal";
      }
      return out;
    }

    if (type === "wall_bump") {
      /* Kiểu 2: Bật Nảy Mạnh & Cục U Bốc Khói */
      var flipEnd = 0.46;
      var recStart2 = d * 0.84;
      var flipDir = side === "right" ? -1 : 1;
      if (t < flipEnd) {
        var p2 = t / flipEnd;
        out.rotExtra = flipDir * easeOutCubic(p2) * Math.PI * 2;
        if (p2 < 0.24) {
          out.sx = 0.72;
          out.sy = 1.30;
        } else {
          out.sx = 1.07;
          out.sy = 0.93;
        }
        out.expr = "squeezed";
      } else if (t < recStart2) {
        var p2b = (t - flipEnd) / (recStart2 - flipEnd);
        var dec2 = 1.0 - p2b * 0.32;
        out.ox = Math.sin(t * 12.2) * 4.4 * dec2;
        out.tilt = Math.sin(t * 12.2) * 0.25 * dec2;
        out.headTilt = Math.sin(t * 12.2 + 0.7) * 0.30 * dec2;
        out.sx = 1.0 + Math.sin(t * 14) * 0.06 * dec2;
        out.sy = 1.0 - Math.sin(t * 14) * 0.06 * dec2;
        out.expr = "dizzy";
      } else {
        var r2 = clamp((t - recStart2) / (d - recStart2), 0, 1);
        var sh2 = Math.sin(r2 * Math.PI * 3) * (1 - r2);
        out.headTilt = sh2 * 0.30;
        out.expr = r2 < 0.5 ? "squeezed" : "normal";
      }
      return out;
    }

    if (type === "wall_pinball") {
      /* Kiểu 3: Đập Cao Su Lảo Đảo (Pinball) — mắt X_X -> @_@ */
      var bounceEnd = 0.50;
      var recStart3 = d * 0.84;
      if (t < bounceEnd) {
        var rubber = Math.sin(t * 28) * Math.exp(-t * 4.2);
        out.sx = 1.0 + rubber * 0.34;
        out.sy = 1.0 - rubber * 0.34;
        out.tilt = Math.sin(t * 22) * 0.32 * (1 - t / bounceEnd * 0.3);
        out.expr = "knockout";
      } else if (t < recStart3) {
        var p3 = (t - bounceEnd) / (recStart3 - bounceEnd);
        var dec3 = 1.0 - p3 * 0.30;
        out.ox = Math.sin(t * 14.5) * 5.8 * dec3;
        out.oy = Math.abs(Math.cos(t * 14.5)) * 2.5 * dec3;
        out.tilt = Math.sin(t * 14.5) * 0.28 * dec3;
        out.headTilt = Math.sin(t * 14.5 + 0.75) * 0.32 * dec3;
        out.expr = p3 < 0.34 ? "knockout" : "dizzy";
      } else {
        var r3 = clamp((t - recStart3) / (d - recStart3), 0, 1);
        var sh3 = Math.sin(r3 * Math.PI * 4) * (1 - r3);
        out.headTilt = sh3 * 0.34;
        out.tilt = sh3 * 0.14;
        out.expr = r3 < 0.5 ? "squeezed" : "normal";
      }
      return out;
    }

    return out;
  }

  /* Lớp hiệu ứng vẽ PHÍA SAU thân pet (tọa độ cục bộ tâm pet = 0, 0) */
  function drawUnderlay(ctx, type, t, dur, wallSide, pal, P) {
    if (!P) return;
    var d = Math.max(0.5, dur || getDuration(type));
    var side = wallSide || "right";
    var cx = side === "left" ? -16 : (side === "right" ? 16 : 0);
    var cy = side === "top" ? -14 : (side === "bottom" ? 14 : 0);
    var cAng = side === "left" ? 0 : (side === "right" ? Math.PI : (side === "top" ? Math.PI * 0.5 : -Math.PI * 0.5));
    var themeTint = (pal && (pal.mid || pal.accent)) || "#f5c8ff";

    if (type === "spin_orbit" && typeof P.drawOrbitSpiral === "function") {
      var alB = t < d * 0.78 ? Math.min(1, t / 0.15) : Math.max(0, 1 - (t - d * 0.78) / (d * 0.22));
      P.drawOrbitSpiral(ctx, 0, 0, t, alB * 0.85, (pal && pal.accent) || themeTint);
    } else if (type === "wall_splat") {
      if (t < 1.10 && typeof P.drawWallContactShadow === "function") {
        var shAl = t < 0.45 ? 1.0 : Math.max(0, 1 - (t - 0.45) / 0.65);
        P.drawWallContactShadow(ctx, cx, cy, cAng, shAl);
      }
      if (t < 0.38 && typeof P.drawWallImpactCushion === "function") {
        P.drawWallImpactCushion(ctx, cx, cy, cAng, t / 0.38, themeTint);
      }
    } else if (type === "wall_bump") {
      if (t < 0.28 && typeof P.drawWallImpactCushion === "function") {
        P.drawWallImpactCushion(ctx, cx, cy, cAng, t / 0.28, (pal && pal.accent) || themeTint);
      }
      if (t < 0.26 && typeof P.drawBonkImpact === "function") {
        P.drawBonkImpact(ctx, cx, cy, t / 0.26);
      }
    } else if (type === "wall_pinball") {
      if (t < 0.40 && typeof P.drawElasticWallWave === "function") {
        P.drawElasticWallWave(ctx, 0, 0, side, t / 0.40, themeTint);
      }
      if (t < 0.22 && typeof P.drawBonkImpact === "function") {
        P.drawBonkImpact(ctx, cx, cy, t / 0.22);
      }
    }
  }

  /* Lớp hiệu ứng vẽ PHÍA TRƯỚC thân pet (tọa độ cục bộ tâm pet = 0, 0) */
  function drawOverlay(ctx, type, t, dur, wallSide, pal, P) {
    if (!P) return;
    var d = Math.max(0.5, dur || getDuration(type));
    var side = wallSide || "right";

    if (type === "spin_wave") {
      var alA = t < d * 0.76 ? Math.min(1, t / 0.18) : Math.max(0, 1 - (t - d * 0.76) / (d * 0.20));
      if (alA > 0.02 && typeof P.drawNauseaTint === "function") {
        P.drawNauseaTint(ctx, 0, -2, 17, alA * 0.55);
      }
      if (t < d * 0.82 && typeof P.drawBubble === "function") {
        for (var i = 0; i < 3; i++) {
          var bp = ((t * 1.15 + i * 0.34) % 1);
          var bx = (i - 1) * 11 + Math.sin(t * 5 + i * 2) * 3.5;
          var by = -14 - bp * 24;
          P.drawBubble(ctx, bx, by, 2.2 + (1 - bp) * 2.2, (1 - bp) * alA * 0.88);
        }
      }
      if (typeof P.drawDizzyHalo === "function") {
        P.drawDizzyHalo(ctx, 0, -30, t, alA * 0.85, 0.92);
      }
      return;
    }

    if (type === "spin_orbit") {
      var alB = t < d * 0.74 ? Math.min(1, t / 0.14) : Math.max(0, 1 - (t - d * 0.74) / (d * 0.20));
      if (alB > 0.02 && typeof P.drawStar === "function") {
        for (var k = 0; k < 4; k++) {
          var a = t * 6.4 + (Math.PI * 2 * k) / 4;
          var rad = 26 + Math.sin(t * 4 + k) * 3.5;
          P.drawStar(ctx, Math.cos(a) * rad, Math.sin(a) * rad * 0.65, 3.6, (pal && pal.accent) || "#ffe896", alB * 0.92, t * 4);
        }
      }
      return;
    }

    if (type === "spin_soul") {
      var sStart = d * 0.22;
      var sPeak = d * 0.70;
      var sEnd = d * 0.80;
      if (t >= sStart && t <= sEnd && typeof P.drawGhostSoul === "function") {
        var rise = 0;
        var alpha = 1;
        if (t < sPeak) {
          var u = (t - sStart) / (sPeak - sStart);
          rise = easeOutCubic(Math.min(1, u * 1.4));
          alpha = Math.min(1, u * 5);
        } else {
          var snap = (t - sPeak) / (sEnd - sPeak);
          rise = 1 - snap * snap;
          alpha = 1 - snap * 0.85;
        }
        var gx = Math.sin(t * 5.2) * 5.5 * rise;
        var gy = -14 - rise * 34;
        P.drawGhostSoul(ctx, gx, gy, t, alpha * 0.92, pal);
      }
      return;
    }

    if (type === "wall_splat") {
      if (t >= 0.24 && typeof P.drawDizzyHalo === "function") {
        var hAl1 = t < d * 0.82 ? Math.min(1, (t - 0.24) / 0.16) : Math.max(0, 1 - (t - d * 0.82) / (d * 0.18));
        P.drawDizzyHalo(ctx, 0, -30, t, hAl1, 1.02);
      }
      return;
    }

    if (type === "wall_bump") {
      if (t >= 0.16 && t < d * 0.94 && typeof P.drawCartoonBump === "function") {
        var bAl = t < d * 0.80 ? Math.min(1, (t - 0.16) / 0.14) : Math.max(0, 1 - (t - d * 0.80) / (d * 0.14));
        var bx2 = side === "left" ? -10 : (side === "right" ? 10 : 4);
        P.drawCartoonBump(ctx, bx2, -17, t, bAl);
      }
      if (t >= 0.30 && typeof P.drawDizzyHalo === "function") {
        var hAl2 = t < d * 0.84 ? Math.min(1, (t - 0.30) / 0.16) : Math.max(0, 1 - (t - d * 0.84) / (d * 0.16));
        P.drawDizzyHalo(ctx, 0, -33, t, hAl2, 1.04);
      }
      return;
    }

    if (type === "wall_pinball") {
      if (t >= 0.14 && typeof P.drawDizzyHalo === "function") {
        var hAl3 = t < d * 0.84 ? Math.min(1, (t - 0.14) / 0.14) : Math.max(0, 1 - (t - d * 0.84) / (d * 0.16));
        P.drawDizzyHalo(ctx, 0, -31, t, hAl3, 1.08);
      }
    }
  }

  global.MascotDizzyFX = {
    SPIN_TYPES: SPIN_TYPES,
    WALL_TYPES: WALL_TYPES,
    isSpinType: isSpinType,
    isWallType: isWallType,
    isDizzyType: isDizzyType,
    getDuration: getDuration,
    nextSpinType: function () { return spinBag.next(); },
    nextWallType: function () { return wallBag.next(); },
    createSpinTracker: createSpinTracker,
    computePose: computePose,
    drawUnderlay: drawUnderlay,
    drawOverlay: drawOverlay
  };
})(window);