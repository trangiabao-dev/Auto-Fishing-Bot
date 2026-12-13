(function (global) {
  "use strict";

  var P = global.MascotPrimitives;
  var Reg = global.MascotRegistry;
  if (!P) return;

  var STORAGE_KEY = "af_ui_face_cfg_v26";
  var MAX_CUSTOM_SLOTS = 3;
  var CUSTOM_SLOT_IDS = ["custom_1", "custom_2", "custom_3"];

  var VALID_STYLES = [
    "auto",
    "mochi",
    "classic_25d",
    "starry",
    "sleepy_chill",
    "uwu_peach",
    "plush_kawaii",
    "bean",
    "calcifer"
  ];
  var VALID_EXPRS = ["normal", "happy", "squeezed", "surprised", "sleep", "blink"];

  var STYLE_META = [
    { id: "auto",         label: "Mặc định theo Pet" },
    { id: "mochi",        label: "Mặt Mochi Nhỏ" },
    { id: "classic_25d",  label: "Mặt 2.5D Cơ Bản" },
    { id: "starry",       label: "Mắt Sao Lấp Lánh" },
    { id: "sleepy_chill", label: "Mắt Lim Dim Êm" },
    { id: "uwu_peach",    label: "Nũng Nịu UwU" },
    { id: "plush_kawaii", label: "Kẹo Bông Kawaii" },
    { id: "bean",         label: "Mặt Đậu Ngố" },
    { id: "calcifer",     label: "Mặt Tinh Nghịch" }
  ];

  var EXPR_OPTIONS = [
    { id: "normal",    label: "Bình thường (•‿•)" },
    { id: "happy",     label: "Vui vẻ (^ ^)" },
    { id: "squeezed",  label: "Nhắm tịt (> <)" },
    { id: "surprised", label: "Ngạc nhiên (O_O)" },
    { id: "sleep",     label: "Ngủ lim dim (u u)" },
    { id: "blink",     label: "Chớp mắt (- -)" }
  ];

  var TRIGGER_FIELDS = [
    { key: "normal",         label: "Bình thường / Bay",     defaultExpr: "normal" },
    { key: "affection",      label: "Chạm / Vuốt ve",        defaultExpr: "happy" },
    { key: "celebrate",      label: "Nhấp đúp / Ăn mừng",    defaultExpr: "happy" },
    { key: "drag",           label: "Khi bị kéo thả",        defaultExpr: "squeezed" },
    { key: "sneeze",         label: "Hắt xì (pha hít vào)",  defaultExpr: "squeezed" },
    { key: "elemental_cast", label: "Tụ lực / Combo 5x",     defaultExpr: "squeezed" },
    { key: "startle",        label: "Cá cắn / Giật mình",    defaultExpr: "surprised" },
    { key: "sleep",          label: "Khi đi ngủ",            defaultExpr: "sleep" }
  ];

  /* Khung mặc định bất biến (không bao giờ ghi đè trực tiếp) */
  var DEFAULT_PROFILE = {
    name: "Mặc định",
    style: "auto",
    map: {
      normal: "normal",
      affection: "happy",
      celebrate: "happy",
      drag: "squeezed",
      sneeze: "squeezed",
      elemental_cast: "squeezed",
      startle: "surprised",
      sleep: "sleep"
    }
  };

  function cloneProfile(src, overrideName) {
    var base = src || DEFAULT_PROFILE;
    var mapOut = {};
    for (var i = 0; i < TRIGGER_FIELDS.length; i++) {
      var k = TRIGGER_FIELDS[i].key;
      var val = base.map && base.map[k];
      mapOut[k] = VALID_EXPRS.indexOf(val) !== -1 ? val : TRIGGER_FIELDS[i].defaultExpr;
    }
    return {
      name: overrideName || base.name || "Tùy chỉnh",
      style: VALID_STYLES.indexOf(base.style) !== -1 ? base.style : "auto",
      map: mapOut
    };
  }

  function cloneState(st) {
    var out = { activeSlot: "default", slots: {} };
    if (!st || typeof st !== "object") return out;
    if (st.slots && typeof st.slots === "object") {
      for (var i = 0; i < CUSTOM_SLOT_IDS.length; i++) {
        var sid = CUSTOM_SLOT_IDS[i];
        if (st.slots[sid] && typeof st.slots[sid] === "object") {
          out.slots[sid] = cloneProfile(st.slots[sid], "Tùy chỉnh " + (i + 1));
        }
      }
    }
    if (st.activeSlot === "default" || out.slots[st.activeSlot]) {
      out.activeSlot = st.activeSlot;
    }
    return out;
  }

  function loadLocalState() {
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      if (raw) return cloneState(JSON.parse(raw));
    } catch (e) {}
    return cloneState(null);
  }

  function saveLocalState(st) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(st));
    } catch (e) {}
  }

  /* ==================== HELPERS & 8 BỘ VẼ KHUÔN MẶT (STRATEGY PATTERN) ==================== */
  var rawDrawFace25D = P.drawFace25D;

  function _faceGeom(cx, cy, spread, eyeR, yYaw, spreadScale) {
    var yaw = yYaw || 0;
    var sp = spread * spreadScale;
    var leftSpread = sp * (1 - Math.max(0, yaw) * 0.22);
    var rightSpread = sp * (1 - Math.max(0, -yaw) * 0.22);
    return {
      yaw: yaw,
      ay: Math.abs(yaw),
      lx: cx - leftSpread,
      rx: cx + rightSpread,
      lScale: 1 - Math.max(0, yaw) * 0.18,
      rScale: 1 - Math.max(0, -yaw) * 0.18,
      er: Math.max(1.4, eyeR)
    };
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

  /* 1. Mặt Mochi Nhỏ (tỉ lệ chuẩn hóa theo eyeR để khớp mọi pet lớn nhỏ) */
  function rawDrawFaceMochi(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var op = opacity === undefined ? 1.0 : opacity;
    var g = _faceGeom(cx, cy, spread, eyeR, yYaw, 0.78);
    var ink = (pal && pal.eye) ? pal.eye : "#3b1c12";
    var blush = (pal && pal.blush) ? pal.blush : "rgba(255, 138, 152, 0.56)";
    var r = g.er * 0.68;

    ctx.save();
    ctx.globalAlpha = op;

    ctx.fillStyle = blush;
    ctx.beginPath();
    ctx.ellipse(g.lx - r * 1.6 * g.lScale, cy + r * 1.1, r * 1.45 * g.lScale, r * 0.78, 0, 0, Math.PI * 2);
    ctx.ellipse(g.rx + r * 1.6 * g.rScale, cy + r * 1.1, r * 1.45 * g.rScale, r * 0.78, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = ink;
    ctx.fillStyle = ink;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    if (expr === "happy") {
      ctx.lineWidth = Math.max(1.3, r * 0.72);
      ctx.beginPath();
      ctx.arc(g.lx, cy + r * 0.4, r * 1.12 * g.lScale, Math.PI * 1.12, Math.PI * 1.88);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(g.rx, cy + r * 0.4, r * 1.12 * g.rScale, Math.PI * 1.12, Math.PI * 1.88);
      ctx.stroke();
    } else if (expr === "squeezed") {
      ctx.lineWidth = Math.max(1.3, r * 0.7);
      ctx.beginPath();
      ctx.moveTo(g.lx - r * 1.05 * g.lScale, cy - r * 0.6);
      ctx.lineTo(g.lx + r * 0.72 * g.lScale, cy + r * 0.1);
      ctx.lineTo(g.lx - r * 1.05 * g.lScale, cy + r * 0.8);
      ctx.moveTo(g.rx + r * 1.05 * g.rScale, cy - r * 0.6);
      ctx.lineTo(g.rx - r * 0.72 * g.rScale, cy + r * 0.1);
      ctx.lineTo(g.rx + r * 1.05 * g.rScale, cy + r * 0.8);
      ctx.stroke();
    } else if (expr === "sleep") {
      ctx.lineWidth = Math.max(1.25, r * 0.68);
      ctx.beginPath();
      ctx.arc(g.lx, cy - r * 0.15, r * 1.05 * g.lScale, 0.22, Math.PI - 0.22);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(g.rx, cy - r * 0.15, r * 1.05 * g.rScale, 0.22, Math.PI - 0.22);
      ctx.stroke();
    } else if (expr === "blink") {
      ctx.lineWidth = Math.max(1.25, r * 0.65);
      ctx.beginPath();
      ctx.moveTo(g.lx - r * 1.15 * g.lScale, cy + r * 0.15);
      ctx.quadraticCurveTo(g.lx, cy + r * 0.72, g.lx + r * 1.15 * g.lScale, cy + r * 0.15);
      ctx.moveTo(g.rx - r * 1.15 * g.rScale, cy + r * 0.15);
      ctx.quadraticCurveTo(g.rx, cy + r * 0.72, g.rx + r * 1.15 * g.rScale, cy + r * 0.15);
      ctx.stroke();
    } else {
      var mult = expr === "surprised" ? 1.24 : 1.0;
      var eyes = [{ x: g.lx, s: g.lScale }, { x: g.rx, s: g.rScale }];
      for (var i = 0; i < 2; i++) {
        var er = r * mult;
        ctx.fillStyle = ink;
        ctx.beginPath();
        ctx.ellipse(eyes[i].x, cy, er * 0.96 * eyes[i].s, er * 1.04, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(eyes[i].x - er * 0.28 * eyes[i].s, cy - er * 0.32, Math.max(0.55, er * 0.32) * eyes[i].s, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    if (!hideMouth) {
      var mx = cx + g.yaw * 0.6;
      var my = cy + r * 1.18;
      ctx.strokeStyle = ink;
      ctx.fillStyle = ink;
      ctx.lineWidth = Math.max(1.1, r * 0.58);
      if (expr === "surprised") {
        ctx.beginPath();
        ctx.ellipse(mx, my + r * 0.3, r * 0.58, r * 0.74, 0, 0, Math.PI * 2);
        ctx.fill();
      } else if (expr === "sleep") {
        ctx.beginPath();
        ctx.arc(mx, my + r * 0.18, r * 0.52, 0.12, Math.PI - 0.12);
        ctx.stroke();
      } else if (expr === "happy" || expr === "squeezed") {
        ctx.beginPath();
        ctx.moveTo(mx - r * 1.12 * (1 - g.ay * 0.1), my - r * 0.1);
        ctx.quadraticCurveTo(mx - r * 0.5, my + r * 0.88, mx, my + r * 0.1);
        ctx.quadraticCurveTo(mx + r * 0.5, my + r * 0.88, mx + r * 1.12 * (1 - g.ay * 0.1), my - r * 0.1);
        ctx.stroke();
      } else {
        ctx.beginPath();
        ctx.moveTo(mx - r * 0.98 * (1 - g.ay * 0.1), my);
        ctx.quadraticCurveTo(mx - r * 0.45, my + r * 0.68, mx, my + r * 0.08);
        ctx.quadraticCurveTo(mx + r * 0.45, my + r * 0.68, mx + r * 0.98 * (1 - g.ay * 0.1), my);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  /* 2. Mắt Sao Lấp Lánh */
  function rawDrawFaceStarry(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var op = opacity === undefined ? 1.0 : opacity;
    var g = _faceGeom(cx, cy, spread, eyeR, yYaw, 0.90);
    var ink = (pal && pal.eye) ? pal.eye : "#3b1c12";
    var r = g.er * 0.86;

    ctx.save();
    ctx.globalAlpha = op;
    ctx.strokeStyle = "rgba(255, 110, 140, 0.68)";
    ctx.lineWidth = Math.max(1.0, r * 0.42);
    ctx.lineCap = "round";
    for (var s = -1; s <= 1; s += 2) {
      var bx = s < 0 ? g.lx - r * 1.35 * g.lScale : g.rx + r * 1.35 * g.rScale;
      var sc = s < 0 ? g.lScale : g.rScale;
      ctx.beginPath();
      ctx.moveTo(bx - r * 0.35 * sc, cy + r * 1.25);
      ctx.lineTo(bx + r * 0.1 * sc, cy + r * 0.72);
      ctx.moveTo(bx + r * 0.15 * sc, cy + r * 1.25);
      ctx.lineTo(bx + r * 0.6 * sc, cy + r * 0.72);
      ctx.stroke();
    }

    if (expr === "happy") {
      drawStar4(ctx, g.lx, cy, r * 1.35 * g.lScale, "#ff8c00", op);
      drawStar4(ctx, g.rx, cy, r * 1.35 * g.rScale, "#ff8c00", op);
    } else if (expr === "sleep" || expr === "blink" || expr === "squeezed") {
      rawDrawFaceMochi(ctx, cx, cy, spread * 1.05, eyeR, pal, expr, yYaw, true, opacity);
    } else {
      var mult = expr === "surprised" ? 1.2 : 1.0;
      var eyes = [{ x: g.lx, s: g.lScale }, { x: g.rx, s: g.rScale }];
      for (var i = 0; i < 2; i++) {
        var er = r * mult;
        ctx.fillStyle = ink;
        ctx.beginPath();
        ctx.ellipse(eyes[i].x, cy, er * 0.94 * eyes[i].s, er * 1.08, 0, 0, Math.PI * 2);
        ctx.fill();
        drawStar4(ctx, eyes[i].x + er * 0.18 * eyes[i].s, cy - er * 0.25, er * 0.56 * eyes[i].s, "#fff5b8", op);
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(eyes[i].x - er * 0.28 * eyes[i].s, cy + er * 0.38, Math.max(0.5, er * 0.2), 0, Math.PI * 2);
        ctx.fill();
      }
    }

    if (!hideMouth) {
      var mx = cx + g.yaw * 0.6;
      var my = cy + r * 1.1;
      ctx.strokeStyle = ink;
      ctx.fillStyle = ink;
      ctx.lineWidth = Math.max(1.1, r * 0.48);
      if (expr === "surprised") {
        ctx.beginPath();
        ctx.arc(mx, my + r * 0.25, r * 0.45, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.beginPath();
        ctx.arc(mx - r * 0.42, my, r * 0.42, 0.15, Math.PI - 0.05);
        ctx.arc(mx + r * 0.42, my, r * 0.42, 0.05, Math.PI - 0.15);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  /* 3. Mắt Lim Dim Êm */
  function rawDrawFaceSleepyChill(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var op = opacity === undefined ? 1.0 : opacity;
    var g = _faceGeom(cx, cy, spread, eyeR, yYaw, 0.88);
    var ink = (pal && pal.eye) ? pal.eye : "#3b1c12";
    var blush = (pal && pal.blush) ? pal.blush : "rgba(255, 138, 152, 0.58)";
    var r = g.er * 0.82;

    ctx.save();
    ctx.globalAlpha = op;
    ctx.fillStyle = blush;
    ctx.beginPath();
    ctx.ellipse(g.lx - r * 1.15 * g.lScale, cy + r * 1.15, r * 1.3 * g.lScale, r * 0.72, 0, 0, Math.PI * 2);
    ctx.ellipse(g.rx + r * 1.15 * g.rScale, cy + r * 1.15, r * 1.3 * g.rScale, r * 0.72, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = ink;
    ctx.fillStyle = ink;
    ctx.lineCap = "round";

    if (expr === "surprised") {
      var eyes = [{ x: g.lx, s: g.lScale }, { x: g.rx, s: g.rScale }];
      for (var i = 0; i < 2; i++) {
        ctx.fillStyle = ink;
        ctx.beginPath();
        ctx.arc(eyes[i].x, cy, r * 1.05 * eyes[i].s, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(eyes[i].x - r * 0.25, cy - r * 0.3, r * 0.32, 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (expr === "happy" || expr === "squeezed" || expr === "sleep" || expr === "blink") {
      rawDrawFaceMochi(ctx, cx, cy, spread * 1.06, eyeR, pal, expr, yYaw, true, opacity);
    } else {
      var pair = [{ x: g.lx, s: g.lScale }, { x: g.rx, s: g.rScale }];
      for (var k = 0; k < 2; k++) {
        var ex = pair[k].x, sc = pair[k].s;
        ctx.fillStyle = ink;
        ctx.beginPath();
        ctx.arc(ex, cy + r * 0.1, r * 0.9 * sc, 0, Math.PI);
        ctx.closePath();
        ctx.fill();
        ctx.lineWidth = Math.max(1.3, r * 0.62);
        ctx.beginPath();
        ctx.moveTo(ex - r * 1.08 * sc, cy + r * 0.08);
        ctx.quadraticCurveTo(ex, cy + r * 0.38, ex + r * 1.08 * sc, cy + r * 0.08);
        ctx.stroke();
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(ex - r * 0.28 * sc, cy + r * 0.42, Math.max(0.45, r * 0.22), 0, Math.PI * 2);
        ctx.fill();
      }
    }

    if (!hideMouth) {
      var mx = cx + g.yaw * 0.6;
      var my = cy + r * 1.05;
      ctx.strokeStyle = ink;
      ctx.lineWidth = Math.max(1.1, r * 0.48);
      ctx.beginPath();
      ctx.arc(mx, my, r * 0.56, 0.15, Math.PI - 0.15);
      ctx.stroke();
    }
    ctx.restore();
  }

  /* 4. Nũng Nịu UwU */
  function rawDrawFaceUwuPeach(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var op = opacity === undefined ? 1.0 : opacity;
    var g = _faceGeom(cx, cy, spread, eyeR, yYaw, 0.84);
    var ink = (pal && pal.eye) ? pal.eye : "#3b1c12";
    var blush = (pal && pal.blush) ? pal.blush : "rgba(255, 134, 156, 0.62)";
    var r = g.er * 0.76;

    ctx.save();
    ctx.globalAlpha = op;
    ctx.fillStyle = blush;
    ctx.beginPath();
    ctx.ellipse(g.lx - r * 1.3 * g.lScale, cy + r * 1.15, r * 1.38 * g.lScale, r * 0.8, 0, 0, Math.PI * 2);
    ctx.ellipse(g.rx + r * 1.3 * g.rScale, cy + r * 1.15, r * 1.38 * g.rScale, r * 0.8, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,0.68)";
    ctx.beginPath();
    ctx.arc(g.lx - r * 1.45 * g.lScale, cy + r * 0.95, Math.max(0.5, r * 0.24), 0, Math.PI * 2);
    ctx.arc(g.rx + r * 1.15 * g.rScale, cy + r * 0.95, Math.max(0.5, r * 0.24), 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = ink;
    ctx.fillStyle = ink;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.lineWidth = Math.max(1.35, r * 0.68);

    if (expr === "surprised") {
      ctx.beginPath();
      ctx.arc(g.lx, cy, r * 0.95 * g.lScale, 0, Math.PI * 2);
      ctx.arc(g.rx, cy, r * 0.95 * g.rScale, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(g.lx - r * 0.25, cy - r * 0.28, r * 0.3, 0, Math.PI * 2);
      ctx.arc(g.rx - r * 0.25, cy - r * 0.28, r * 0.3, 0, Math.PI * 2);
      ctx.fill();
    } else if (expr === "squeezed") {
      rawDrawFaceMochi(ctx, cx, cy, spread * 1.02, eyeR, pal, "squeezed", yYaw, true, opacity);
    } else if (expr === "happy") {
      ctx.beginPath();
      ctx.arc(g.lx, cy + r * 0.45, r * 1.05 * g.lScale, Math.PI * 1.15, Math.PI * 1.85);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(g.rx, cy + r * 0.45, r * 1.05 * g.rScale, Math.PI * 1.15, Math.PI * 1.85);
      ctx.stroke();
    } else {
      ctx.beginPath();
      ctx.arc(g.lx, cy - r * 0.1, r * 0.92 * g.lScale, 0.2, Math.PI - 0.2);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(g.rx, cy - r * 0.1, r * 0.92 * g.rScale, 0.2, Math.PI - 0.2);
      ctx.stroke();
    }

    if (!hideMouth) {
      var mx = cx + g.yaw * 0.6;
      var my = cy + r * 1.05;
      ctx.strokeStyle = ink;
      ctx.lineWidth = Math.max(1.15, r * 0.56);
      if (expr === "squeezed") {
        ctx.beginPath();
        ctx.moveTo(mx - r * 1.0, my + r * 0.1);
        ctx.lineTo(mx - r * 0.45, my - r * 0.25);
        ctx.lineTo(mx, my + r * 0.2);
        ctx.lineTo(mx + r * 0.45, my - r * 0.25);
        ctx.lineTo(mx + r * 1.0, my + r * 0.1);
        ctx.stroke();
      } else {
        ctx.beginPath();
        ctx.moveTo(mx - r * 0.95, my);
        ctx.quadraticCurveTo(mx - r * 0.42, my + r * 0.7, mx, my + r * 0.1);
        ctx.quadraticCurveTo(mx + r * 0.42, my + r * 0.7, mx + r * 0.95, my);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  /* 5. Kẹo Bông Kawaii */
  function rawDrawFacePlushKawaii(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var op = opacity === undefined ? 1.0 : opacity;
    var g = _faceGeom(cx, cy, spread, eyeR, yYaw, 0.82);
    var ink = (pal && pal.eye) ? pal.eye : "#3b1c12";
    var blush = (pal && pal.blush) ? pal.blush : "rgba(255, 138, 152, 0.56)";
    var r = g.er * 0.74;

    ctx.save();
    ctx.globalAlpha = op;
    ctx.fillStyle = blush;
    ctx.beginPath();
    ctx.arc(g.lx - r * 1.35 * g.lScale, cy + r * 1.25, r * 0.95 * g.lScale, 0, Math.PI * 2);
    ctx.arc(g.rx + r * 1.35 * g.rScale, cy + r * 1.25, r * 0.95 * g.rScale, 0, Math.PI * 2);
    ctx.fill();

    if (expr === "happy" || expr === "squeezed" || expr === "sleep" || expr === "blink") {
      rawDrawFaceMochi(ctx, cx, cy, spread * 1.02, eyeR, pal, expr, yYaw, true, opacity);
    } else {
      var mult = expr === "surprised" ? 1.22 : 1.0;
      var eyes = [{ x: g.lx, s: g.lScale }, { x: g.rx, s: g.rScale }];
      for (var i = 0; i < 2; i++) {
        var er = r * mult;
        ctx.fillStyle = ink;
        ctx.beginPath();
        ctx.ellipse(eyes[i].x, cy, er * 0.82 * eyes[i].s, er * 1.18, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(eyes[i].x - er * 0.2 * eyes[i].s, cy - er * 0.42, Math.max(0.55, er * 0.34) * eyes[i].s, 0, Math.PI * 2);
        ctx.arc(eyes[i].x + er * 0.18 * eyes[i].s, cy + er * 0.38, Math.max(0.35, er * 0.18) * eyes[i].s, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    if (!hideMouth) {
      var mx = cx + g.yaw * 0.6;
      var my = cy + r * 1.15;
      ctx.fillStyle = "#ff7c98";
      ctx.strokeStyle = ink;
      ctx.lineWidth = Math.max(1.0, r * 0.45);
      if (expr === "happy") {
        ctx.beginPath();
        ctx.arc(mx, my - r * 0.15, r * 0.72, 0, Math.PI);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      } else {
        ctx.beginPath();
        ctx.arc(mx, my, r * 0.45, 0.12, Math.PI - 0.12);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  /* 6. Mặt Đậu Ngố */
  function rawDrawFaceBean(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var op = opacity === undefined ? 1.0 : opacity;
    var yaw = yYaw || 0;
    var leftSpread = spread * 0.90 * (1 - Math.max(0, yaw) * 0.22);
    var rightSpread = spread * 0.90 * (1 - Math.max(0, -yaw) * 0.22);
    var lx = cx - leftSpread;
    var rx = cx + rightSpread;
    var lScale = 1 - Math.max(0, yaw) * 0.20;
    var rScale = 1 - Math.max(0, -yaw) * 0.20;
    var ink = (pal && pal.eye) ? pal.eye : "#241826";
    var blush = (pal && pal.blush) ? pal.blush : "rgba(255, 130, 170, 0.62)";

    ctx.save();
    ctx.globalAlpha = op;

    ctx.fillStyle = blush;
    ctx.beginPath();
    ctx.ellipse(lx - 3.6 * lScale, cy + 3.2, 3.6 * lScale, 2.0, 0, 0, Math.PI * 2);
    ctx.ellipse(rx + 3.6 * rScale, cy + 3.2, 3.6 * rScale, 2.0, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = ink;
    ctx.fillStyle = ink;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    if (expr === "happy" || expr === "squeezed" || expr === "sleep" || expr === "blink") {
      rawDrawFaceMochi(ctx, cx, cy, spread * 1.15, eyeR * 1.15, pal, expr, yaw, hideMouth, op);
      ctx.restore();
      return;
    }

    var mult = expr === "surprised" ? 1.18 : 1.0;
    var eyes = [{ x: lx, s: lScale }, { x: rx, s: rScale }];
    for (var i = 0; i < 2; i++) {
      var ex = eyes[i].x, es = eyes[i].s;
      var rw = eyeR * 0.72 * es * mult;
      var rh = eyeR * 1.28 * mult;
      ctx.fillStyle = ink;
      ctx.beginPath();
      ctx.ellipse(ex, cy - 0.2, rw, rh, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.ellipse(ex + rw * 0.12, cy - rh * 0.42, rw * 0.45, rh * 0.34, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    if (!hideMouth) {
      var mx = cx + yaw * 0.7;
      if (expr === "surprised") {
        ctx.fillStyle = ink;
        ctx.beginPath();
        ctx.ellipse(mx, cy + 4.2, 1.8, 2.2, 0, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.fillStyle = "#ff7c98";
        ctx.beginPath();
        ctx.arc(mx, cy + 3.0, 2.3, 0, Math.PI);
        ctx.closePath();
        ctx.fill();
        ctx.strokeStyle = ink;
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  /* 7. Mặt Tinh Nghịch */
  function rawDrawFaceCalcifer(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var op = opacity === undefined ? 1.0 : opacity;
    var yaw = yYaw || 0;
    var leftSpread = spread * 0.94 * (1 - Math.max(0, yaw) * 0.22);
    var rightSpread = spread * 0.94 * (1 - Math.max(0, -yaw) * 0.22);
    var lx = cx - leftSpread;
    var rx = cx + rightSpread;
    var lScale = 1 - Math.max(0, yaw) * 0.20;
    var rScale = 1 - Math.max(0, -yaw) * 0.20;
    var ink = (pal && pal.eye) ? pal.eye : "#261620";
    var blush = (pal && pal.blush) ? pal.blush : "rgba(255, 134, 152, 0.56)";

    ctx.save();
    ctx.globalAlpha = op;

    if (expr === "happy" || expr === "squeezed" || expr === "sleep" || expr === "blink") {
      rawDrawFace25D(ctx, cx, cy, spread, eyeR, pal, expr, yaw, hideMouth, op);
      ctx.restore();
      return;
    }

    ctx.fillStyle = blush;
    ctx.beginPath();
    ctx.ellipse(lx - 3.6 * lScale, cy + 3.4, 3.0 * lScale, 1.7, 0, 0, Math.PI * 2);
    ctx.ellipse(rx + 3.6 * rScale, cy + 3.4, 3.0 * rScale, 1.7, 0, 0, Math.PI * 2);
    ctx.fill();

    var mult = expr === "surprised" ? 1.18 : 1.0;
    var glance = yaw * 1.1;
    var eyes = [{ x: lx, s: lScale }, { x: rx, s: rScale }];
    for (var i = 0; i < 2; i++) {
      var ex = eyes[i].x, es = eyes[i].s;
      var er = eyeR * 1.08 * mult;
      ctx.fillStyle = "#ffffff";
      ctx.strokeStyle = ink;
      ctx.lineWidth = 1.05;
      ctx.beginPath();
      ctx.ellipse(ex, cy, er * 0.95 * es, er * 1.05, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = ink;
      ctx.beginPath();
      ctx.arc(ex + glance * es, cy + 0.2, er * 0.48 * es, 0, Math.PI * 2);
      ctx.fill();
    }

    if (!hideMouth) {
      var mx = cx + yaw * 0.7;
      ctx.strokeStyle = ink;
      ctx.fillStyle = ink;
      ctx.lineWidth = 1.3;
      ctx.lineCap = "round";
      if (expr === "surprised") {
        ctx.beginPath();
        ctx.ellipse(mx, cy + 4.3, 1.6, 2.0, 0, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.beginPath();
        ctx.moveTo(mx - 2.6, cy + 3.6);
        ctx.quadraticCurveTo(mx, cy + 5.6, mx + 2.6, cy + 3.4);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  var RENDERERS = {
    classic_25d: rawDrawFace25D,
    mochi: rawDrawFaceMochi,
    starry: rawDrawFaceStarry,
    sleepy_chill: rawDrawFaceSleepyChill,
    uwu_peach: rawDrawFaceUwuPeach,
    plush_kawaii: rawDrawFacePlushKawaii,
    bean: rawDrawFaceBean,
    calcifer: rawDrawFaceCalcifer
  };

  /* ==================== TRẠNG THÁI SAVED / DRAFT & COPY-ON-WRITE ==================== */
  var savedState = loadLocalState();
  var liveState = cloneState(savedState);

  function getActiveProfile(st) {
    var target = st || liveState;
    if (target.activeSlot !== "default" && target.slots[target.activeSlot]) {
      return target.slots[target.activeSlot];
    }
    return DEFAULT_PROFILE;
  }

  function getEffectiveStyle() {
    var prof = getActiveProfile(liveState);
    return prof.style || "auto";
  }

  function dispatchFaceChanged() {
    try {
      global.dispatchEvent(new CustomEvent("af:face-changed"));
    } catch (e) {}
  }

  /* Bọc (Decorator) P.drawFace25D và cung cấp P.drawFaceMochi để mọi pet tự đồng bộ */
  P.drawFace25D = function (ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var style = getEffectiveStyle();
    var fn = style === "auto" ? rawDrawFace25D : (RENDERERS[style] || rawDrawFace25D);
    return fn(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity);
  };

  P.drawFaceMochi = function (ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity) {
    var style = getEffectiveStyle();
    var fn = style === "auto" ? rawDrawFaceMochi : (RENDERERS[style] || rawDrawFaceMochi);
    return fn(ctx, cx, cy, spread, eyeR, pal, expr, yYaw, hideMouth, opacity);
  };

  /* ==================== COPY-ON-WRITE MUTATORS (TRÊN DRAFT) ==================== */
  function countCustomSlots(st) {
    var c = 0;
    for (var i = 0; i < CUSTOM_SLOT_IDS.length; i++) {
      if (st.slots[CUSTOM_SLOT_IDS[i]]) c++;
    }
    return c;
  }

  function findFirstFreeSlot(st) {
    for (var i = 0; i < CUSTOM_SLOT_IDS.length; i++) {
      if (!st.slots[CUSTOM_SLOT_IDS[i]]) return CUSTOM_SLOT_IDS[i];
    }
    return null;
  }

  function ensureWritableSlot(draft) {
    if (draft.activeSlot !== "default" && draft.slots[draft.activeSlot]) {
      return { slotId: draft.activeSlot, autoBranched: false };
    }
    draft.slots.custom_1 = cloneProfile(DEFAULT_PROFILE, "Tùy chỉnh 1");
    draft.activeSlot = "custom_1";
    return { slotId: "custom_1", autoBranched: true };
  }

  function createNewCustomSlot(draft) {
    var freeId = findFirstFreeSlot(draft);
    if (!freeId) return null;
    var idx = CUSTOM_SLOT_IDS.indexOf(freeId) + 1;
    var source = getActiveProfile(draft);
    draft.slots[freeId] = cloneProfile(source, "Tùy chỉnh " + idx);
    draft.activeSlot = freeId;
    return freeId;
  }

  /* ==================== UI POPUP CONTROLLER & LIVE PREVIEW ==================== */
  var ui = {};
  var previewExpr = "normal";
  var statusHintText = "";
  var previewRaf = null;
  var previewTime = 0;

  function queryUI() {
    ui.backdrop = document.getElementById("mascot-face-backdrop");
    ui.openBtn = document.getElementById("btn-open-face-manager");
    ui.summaryDesc = document.getElementById("tp-face-desc");
    ui.btnX = document.getElementById("mfc-btn-x");
    ui.btnCancel = document.getElementById("mfc-btn-cancel");
    ui.btnSave = document.getElementById("mfc-btn-save");
    ui.slotBar = document.getElementById("mfc-slot-bar");
    ui.styleBar = document.getElementById("mfc-style-bar");
    ui.triggerList = document.getElementById("mfc-trigger-list");
    ui.hintEl = document.getElementById("mfc-hint");
    ui.previewCanvas = document.getElementById("mfc-preview-canvas");
    ui.previewBadge = document.getElementById("mfc-preview-badge");
  }

  function styleLabelById(id) {
    for (var i = 0; i < STYLE_META.length; i++) {
      if (STYLE_META[i].id === id) return STYLE_META[i].label;
    }
    return "Mặc định theo Pet";
  }

  function exprLabelById(id) {
    for (var i = 0; i < EXPR_OPTIONS.length; i++) {
      if (EXPR_OPTIONS[i].id === id) return EXPR_OPTIONS[i].label;
    }
    return id;
  }

  function syncSummaryBadge() {
    if (!ui.summaryDesc) ui.summaryDesc = document.getElementById("tp-face-desc");
    if (!ui.summaryDesc) return;
    var prof = getActiveProfile(savedState);
    var slotLabel = savedState.activeSlot === "default" ? "Mặc định" : prof.name;
    ui.summaryDesc.textContent = slotLabel + " · " + styleLabelById(prof.style);
  }

  function resolvePreviewPetDef() {
    if (!Reg) return null;
    var root = document.documentElement;
    var id = root.getAttribute("data-mascot-id") || "auto";
    var theme = root.getAttribute("data-theme") || "firefly";
    if (id === "auto" || !Reg.get(id)) {
      var defId = Reg.THEME_DEFAULT_MASCOT[theme] || "dragon";
      return Reg.get(defId) || Reg.getAll()[0];
    }
    return Reg.get(id);
  }

  function resolvePreviewPalette(def) {
    if (!Reg) return null;
    var root = document.documentElement;
    var tint = root.getAttribute("data-mascot-tint") || "original";
    var theme = root.getAttribute("data-theme") || "firefly";
    if (tint === "theme") return Reg.PALETTES[theme] || Reg.PALETTES.firefly;
    var origin = (def && def.originTheme) || theme;
    return Reg.PALETTES[origin] || Reg.PALETTES.firefly;
  }

  function drawPreviewFrame() {
    if (!ui.backdrop || !ui.backdrop.classList.contains("open")) {
      previewRaf = null;
      return;
    }
    previewTime += 0.016;
    if (ui.previewCanvas && ui.previewCanvas.getContext) {
      var pCtx = ui.previewCanvas.getContext("2d");
      var def = resolvePreviewPetDef();
      var pal = resolvePreviewPalette(def);
      if (pCtx && def && pal) {
        var cw = ui.previewCanvas.width;
        var ch = ui.previewCanvas.height;
        pCtx.setTransform(1, 0, 0, 1, 0, 0);
        pCtx.clearRect(0, 0, cw, ch);
        pCtx.save();
        var cfg = def.avatarView || { cx: 32, cy: 33, sc: 0.80, yaw: 0.15 };
        var factor = cw / 64;
        pCtx.translate(cfg.cx * factor, cfg.cy * factor);
        pCtx.scale(cfg.sc * factor * 1.06, cfg.sc * factor * 1.06);
        var fakeTrail = [];
        for (var i = 0; i < 11; i++) {
          fakeTrail.push({ x: -cfg.yaw * i * 3.8, y: i * 0.45 });
        }
        try {
          def.draw(pCtx, pal, previewExpr, {
            x: 0, y: 0, vx: 0, vy: 0,
            yaw: Math.sin(previewTime * 1.1) * 0.35,
            tilt: 0, headTilt: Math.sin(previewTime * 1.5) * 0.06,
            squashX: 1, squashY: 1, spin: 0, spinDir: 1,
            timeSec: previewTime, opacity: 1.0,
            trail: fakeTrail, actionType: "", actionTime: 0
          });
        } catch (err) {}
        if (previewExpr === "sleep" && typeof P.drawSleepBubble === "function") {
          var br = Math.sin(previewTime * 1.8);
          P.drawSleepBubble(pCtx, 8.5, 1.5 - (br + 1) * 0.7, 2.6 + (br + 1) * 2.0, 0.88);
        }
        pCtx.restore();
      }
    }
    previewRaf = requestAnimationFrame(drawPreviewFrame);
  }

  function renderModalUI() {
    if (!ui.slotBar || !ui.styleBar || !ui.triggerList) return;
    var prof = getActiveProfile(liveState);

    /* 1. Thanh nút Slot: Mặc định + Tùy chỉnh 1..3 + Thêm/Xóa */
    ui.slotBar.innerHTML = "";

    var defBtn = document.createElement("button");
    defBtn.type = "button";
    defBtn.className = "mfc-slot-btn" + (liveState.activeSlot === "default" ? " selected" : "");
    defBtn.setAttribute("data-mfc-slot", "default");
    defBtn.textContent = "Mặc định";
    ui.slotBar.appendChild(defBtn);

    for (var i = 0; i < CUSTOM_SLOT_IDS.length; i++) {
      var sid = CUSTOM_SLOT_IDS[i];
      if (!liveState.slots[sid]) continue;
      var sBtn = document.createElement("button");
      sBtn.type = "button";
      sBtn.className = "mfc-slot-btn" + (liveState.activeSlot === sid ? " selected" : "");
      sBtn.setAttribute("data-mfc-slot", sid);
      sBtn.textContent = liveState.slots[sid].name;
      ui.slotBar.appendChild(sBtn);
    }

    var customCount = countCustomSlots(liveState);
    if (customCount < MAX_CUSTOM_SLOTS) {
      var addBtn = document.createElement("button");
      addBtn.type = "button";
      addBtn.className = "mfc-slot-btn mfc-slot-add";
      addBtn.setAttribute("data-mfc-action", "add-slot");
      addBtn.textContent = "+ Thêm (" + customCount + "/3)";
      ui.slotBar.appendChild(addBtn);
    }

    if (liveState.activeSlot !== "default") {
      var delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "mfc-slot-btn mfc-slot-del";
      delBtn.setAttribute("data-mfc-action", "del-slot");
      delBtn.title = "Xóa bản tùy chỉnh đang chọn";
      delBtn.textContent = "Xóa";
      ui.slotBar.appendChild(delBtn);
    }

    /* 2. Thanh chọn Kiểu mặt */
    ui.styleBar.innerHTML = "";
    for (var s = 0; s < STYLE_META.length; s++) {
      var sm = STYLE_META[s];
      var stBtn = document.createElement("button");
      stBtn.type = "button";
      stBtn.className = "mfc-style-chip" + (prof.style === sm.id ? " selected" : "");
      stBtn.setAttribute("data-mfc-style", sm.id);
      stBtn.textContent = sm.label;
      ui.styleBar.appendChild(stBtn);
    }

    /* 3. Danh sách ánh xạ biểu cảm cho từng trạng thái / chọc ghẹo */
    ui.triggerList.innerHTML = "";
    for (var t = 0; t < TRIGGER_FIELDS.length; t++) {
      var tf = TRIGGER_FIELDS[t];
      var row = document.createElement("div");
      row.className = "mfc-row";

      var lbl = document.createElement("span");
      lbl.className = "mfc-row-label";
      lbl.textContent = tf.label;

      var sel = document.createElement("select");
      sel.className = "mfc-select";
      sel.setAttribute("data-mfc-trigger", tf.key);
      var currentExpr = prof.map[tf.key] || tf.defaultExpr;

      for (var o = 0; o < EXPR_OPTIONS.length; o++) {
        var opt = document.createElement("option");
        opt.value = EXPR_OPTIONS[o].id;
        opt.textContent = EXPR_OPTIONS[o].label;
        if (EXPR_OPTIONS[o].id === currentExpr) opt.selected = true;
        sel.appendChild(opt);
      }

      row.appendChild(lbl);
      row.appendChild(sel);
      ui.triggerList.appendChild(row);
    }

    if (ui.hintEl) {
      ui.hintEl.textContent = statusHintText || (
        liveState.activeSlot === "default"
          ? "Đang khóa Mặc định · Chỉnh bất kỳ mục nào sẽ tự tạo Tùy chỉnh 1."
          : "Đang sửa " + prof.name + " · Bấm + Thêm nếu muốn tách bộ mới (tối đa 3)."
      );
    }
    if (ui.previewBadge) {
      ui.previewBadge.textContent = exprLabelById(previewExpr);
    }
  }

  function openModal() {
    queryUI();
    if (!ui.backdrop) return;
    liveState = cloneState(savedState);
    previewExpr = getActiveProfile(liveState).map.normal || "normal";
    statusHintText = "";
    renderModalUI();
    ui.backdrop.classList.add("open");
    ui.backdrop.setAttribute("aria-hidden", "false");
    if (!previewRaf) previewRaf = requestAnimationFrame(drawPreviewFrame);
  }

  function closeModal(revert) {
    if (!ui.backdrop || !ui.backdrop.classList.contains("open")) return;
    if (revert) {
      liveState = cloneState(savedState);
      dispatchFaceChanged();
    }
    ui.backdrop.classList.remove("open");
    ui.backdrop.setAttribute("aria-hidden", "true");
    if (previewRaf) {
      cancelAnimationFrame(previewRaf);
      previewRaf = null;
    }
  }

  function commitSave() {
    savedState = cloneState(liveState);
    saveLocalState(savedState);
    syncSummaryBadge();
    dispatchFaceChanged();

    try {
      if (
        global.pywebview &&
        global.pywebview.api &&
        typeof global.pywebview.api.save_ui_prefs === "function"
      ) {
        global.pywebview.api.save_ui_prefs(null, null, null, null, null, null, savedState);
      }
    } catch (e) {}

    closeModal(false);

    var savedNote = document.getElementById("fx-saved-note");
    if (savedNote) {
      var prof = getActiveProfile(savedState);
      savedNote.textContent = "Đã lưu mặt pet: " + (savedState.activeSlot === "default" ? "Mặc định" : prof.name);
      savedNote.classList.add("show");
      setTimeout(function () { savedNote.classList.remove("show"); }, 1800);
    }
  }

  function bindUIEvents() {
    queryUI();
    syncSummaryBadge();
    if (!ui.backdrop) return;

    if (ui.openBtn) {
      ui.openBtn.addEventListener("click", openModal);
    }
    if (ui.btnX) ui.btnX.addEventListener("click", function () { closeModal(true); });
    if (ui.btnCancel) ui.btnCancel.addEventListener("click", function () { closeModal(true); });
    if (ui.btnSave) ui.btnSave.addEventListener("click", commitSave);

    ui.backdrop.addEventListener("click", function (e) {
      if (e.target === ui.backdrop) {
        closeModal(true);
        return;
      }
      var slotBtn = e.target.closest("[data-mfc-slot]");
      if (slotBtn) {
        var targetSlot = slotBtn.getAttribute("data-mfc-slot");
        if (targetSlot === "default" || liveState.slots[targetSlot]) {
          liveState.activeSlot = targetSlot;
          statusHintText = targetSlot === "default"
            ? "Đã chuyển về Mặc định (các bản tùy chỉnh vẫn được giữ nguyên)."
            : "";
          previewExpr = getActiveProfile(liveState).map.normal || "normal";
          renderModalUI();
          dispatchFaceChanged();
        }
        return;
      }
      var actBtn = e.target.closest("[data-mfc-action]");
      if (actBtn) {
        var act = actBtn.getAttribute("data-mfc-action");
        if (act === "add-slot") {
          var newId = createNewCustomSlot(liveState);
          if (newId) {
            statusHintText = "Đã tạo " + liveState.slots[newId].name + " dựa trên thiết lập đang xem.";
            renderModalUI();
            dispatchFaceChanged();
          }
        } else if (act === "del-slot" && liveState.activeSlot !== "default") {
          var delName = liveState.slots[liveState.activeSlot].name;
          delete liveState.slots[liveState.activeSlot];
          liveState.activeSlot = "default";
          statusHintText = "Đã xóa " + delName + " và quay về Mặc định.";
          previewExpr = DEFAULT_PROFILE.map.normal;
          renderModalUI();
          dispatchFaceChanged();
        }
        return;
      }
      var styleBtn = e.target.closest("[data-mfc-style]");
      if (styleBtn) {
        var pickedStyle = styleBtn.getAttribute("data-mfc-style");
        if (VALID_STYLES.indexOf(pickedStyle) === -1) return;
        var res = ensureWritableSlot(liveState);
        liveState.slots[res.slotId].style = pickedStyle;
        statusHintText = res.autoBranched
          ? "Đã tự chuyển sang Tùy chỉnh 1 (giữ nguyên Mặc định)."
          : "";
        renderModalUI();
        dispatchFaceChanged();
      }
    });

    ui.backdrop.addEventListener("change", function (e) {
      var sel = e.target && e.target.closest ? e.target.closest("[data-mfc-trigger]") : null;
      if (!sel) return;
      var trig = sel.getAttribute("data-mfc-trigger");
      var val = sel.value;
      if (VALID_EXPRS.indexOf(val) === -1) return;
      var res = ensureWritableSlot(liveState);
      liveState.slots[res.slotId].map[trig] = val;
      previewExpr = val;
      statusHintText = res.autoBranched
        ? "Đã tự chuyển sang Tùy chỉnh 1 (giữ nguyên Mặc định)."
        : "";
      renderModalUI();
      dispatchFaceChanged();
    });

    ui.backdrop.addEventListener("focusin", function (e) {
      var sel = e.target && e.target.closest ? e.target.closest("[data-mfc-trigger]") : null;
      if (!sel) return;
      previewExpr = sel.value || "normal";
      if (ui.previewBadge) ui.previewBadge.textContent = exprLabelById(previewExpr);
    });
  }

  /* ==================== PUBLIC API ==================== */
  global.MascotFaceManager = {
    resolveExpression: function (trigger, fallbackExpr) {
      var prof = getActiveProfile(liveState);
      var mapped = prof && prof.map && prof.map[trigger];
      return VALID_EXPRS.indexOf(mapped) !== -1 ? mapped : (fallbackExpr || "normal");
    },
    getStyle: getEffectiveStyle,
    exportConfig: function () {
      return cloneState(savedState);
    },
    importConfig: function (rawCfg, silent) {
      if (!rawCfg || typeof rawCfg !== "object") return;
      savedState = cloneState(rawCfg);
      liveState = cloneState(savedState);
      saveLocalState(savedState);
      syncSummaryBadge();
      if (!silent) dispatchFaceChanged();
    },
    openModal: openModal,
    closeModal: closeModal,
    syncSummaryBadge: syncSummaryBadge
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindUIEvents);
  } else {
    bindUIEvents();
  }
})(window);
