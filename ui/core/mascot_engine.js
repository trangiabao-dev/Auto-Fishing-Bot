(function (global) {
  "use strict";
  var Reg = global.MascotRegistry;
  var P = global.MascotPrimitives;
  var canvas = document.getElementById("mascot-canvas");
  var shell = document.getElementById("app-shell");
  var btnPlay = document.getElementById("btn-mascot-play");
  var counterPill = document.getElementById("counter-pill");
  if (!Reg || !P || !canvas || !shell || !canvas.getContext) return;

  var ctx = canvas.getContext("2d");
  var root = document.documentElement;

  var W = 430, H = 525;
  var SPEED = 1.0, OPACITY = 1.0;
  var HIT_RADIUS = 42, SLEEP_IDLE_SEC = 15.0;
  var INTERACTIVE_SELECTOR =
    "button, input, select, textarea, a, label, .win-tools, .farm-row, " +
    ".pywebview-drag-region, #theme-panel, #modal-backdrop, #mascot-filter-backdrop, #theme-picker-backdrop, #mascot-face-backdrop";

  var rafId = null, lastTs = 0, timeSec = 0;

  var mascot = {
    x: 315, y: 260, vx: 0, vy: 0, tx: 250, ty: 240,
    yaw: 1, targetYaw: 1, turnCooldown: 0, turnBounce: 0,
    tilt: 0, headTilt: 0, squashX: 1, squashY: 1,
    spin: 0, spinDir: 1,
    fsm: "GLIDE", fsmTimer: 3.4, curveSign: 1,
    idleTime: 0, zzzTimer: 0, happy: 0,
    blink: 0, nextBlink: 2.6, doubleBlinkPending: false,
    dragging: false, dragMoved: false, dragSpeed: 0,
    dragStartX: 0, dragStartY: 0, dragOffX: 0, dragOffY: 0,
    lastTapMs: 0,
    startled: 0,
    actionType: "", actionTime: 0, actionDur: 0, actionPhaseFired: false,
    playCycleIdx: 0,
    petAccum: 0, petCooldown: 0, lastHoverX: -999, lastHoverY: -999
  };

  var TRAIL_LEN = 11, trail = [];
  function resetTrail(x, y) {
    trail.length = 0;
    for (var i = 0; i < TRAIL_LEN; i++) {
      trail.push({ x: x - i * 4.5, y: y + i * 1.0 });
    }
  }
  resetTrail(mascot.x, mascot.y);

  var ambient = [], bursts = [], ripples = [], emotes = [], pendingCall = null;

  function currentTheme() {
    var t = root.getAttribute("data-theme") || "firefly";
    return Reg.PALETTES[t] ? t : "firefly";
  }

  function activeMascotDef() {
    var id = root.getAttribute("data-mascot-id") || "auto";
    if (id === "auto" || !Reg.get(id)) {
      var defId = Reg.THEME_DEFAULT_MASCOT[currentTheme()] || "dragon";
      return Reg.get(defId) || Reg.getAll()[0];
    }
    return Reg.get(id);
  }

  function activePalette(def) {
    var tintMode = root.getAttribute("data-mascot-tint") || "original";
    if (tintMode === "theme") {
      return Reg.PALETTES[currentTheme()] || Reg.PALETTES.firefly;
    }
    var origin = (def && def.originTheme) || currentTheme();
    return Reg.PALETTES[origin] || Reg.PALETTES.firefly;
  }

  function isBotRunning() {
    return shell.getAttribute("data-running") === "true";
  }

  function isActive() {
    if (document.hidden) return false;
    if (document.body.classList.contains("fx-paused")) return false;
    if (root.getAttribute("data-mascots") === "off") return false;
    return true;
  }

  function isOverlayOpen() {
    var tp = document.getElementById("theme-panel");
    if (tp && tp.classList.contains("open")) return true;
    var mf = document.getElementById("mascot-filter-backdrop");
    if (mf && mf.classList.contains("open")) return true;
    var thp = document.getElementById("theme-picker-backdrop");
    if (thp && thp.classList.contains("open")) return true;
    var mfc = document.getElementById("mascot-face-backdrop");
    if (mfc && mfc.classList.contains("open")) return true;
    var mb = document.getElementById("modal-backdrop");
    if (mb && !mb.classList.contains("hidden")) return true;
    return false;
  }

  function clamp(v, lo, hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  function getFlightBounds() {
    var mini = shell.classList.contains("is-mini") || H <= 265;
    var minX = mini ? 34 : 42;
    var maxX = Math.max(minX + 20, W - minX);
    var minY = mini ? 34 : 72;
    var maxY = Math.max(minY + 20, H - (mini ? 30 : 42));
    return { minX: minX, maxX: maxX, minY: minY, maxY: maxY, mini: mini };
  }

  function clampMascotToBounds() {
    var b = getFlightBounds();
    var prevX = mascot.x, prevY = mascot.y;
    mascot.x = clamp(mascot.x, b.minX, b.maxX);
    mascot.y = clamp(mascot.y, b.minY, b.maxY);
    mascot.tx = clamp(mascot.tx, b.minX, b.maxX);
    mascot.ty = clamp(mascot.ty, b.minY, b.maxY);
    if (Math.hypot(mascot.x - prevX, mascot.y - prevY) > 24) {
      resetTrail(mascot.x, mascot.y);
    }
  }

  function syncCanvasSize() {
    var cw = Math.max(320, Math.round(shell.clientWidth || 430));
    var ch = Math.max(180, Math.round(shell.clientHeight || 525));
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var needW = Math.round(cw * dpr), needH = Math.round(ch * dpr);
    if (canvas.width !== needW || canvas.height !== needH || W !== cw || H !== ch) {
      W = cw; H = ch;
      canvas.width = needW; canvas.height = needH;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      clampMascotToBounds();
    }
  }

  function startGlide() {
    var b = getFlightBounds();
    var nx = b.minX + Math.random() * (b.maxX - b.minX);
    var ny = b.minY + Math.random() * (b.maxY - b.minY);
    if (Math.hypot(nx - mascot.x, ny - mascot.y) < (b.mini ? 55 : 75)) {
      nx = mascot.x < W * 0.5 ? b.maxX - 18 : b.minX + 18;
    }
    mascot.tx = nx; mascot.ty = ny;
    mascot.fsm = "GLIDE";
    mascot.fsmTimer = 3.2 + Math.random() * 2.6;
    mascot.curveSign = Math.random() < 0.5 ? -1 : 1;
  }

  function startHover() {
    mascot.fsm = "HOVER";
    mascot.fsmTimer = 2.0 + Math.random() * 1.9;
    if (Math.random() < 0.65) {
      mascot.nextBlink = 0.45;
      mascot.doubleBlinkPending = true;
    }
  }

  function wakeUp(withHop) {
    mascot.idleTime = 0;
    if (mascot.fsm === "SLEEP") {
      mascot.fsm = "HOVER";
      mascot.fsmTimer = 1.4;
      mascot.blink = 0.14;
      if (withHop) {
        mascot.vy -= 36;
        mascot.turnBounce = 0.28;
      }
    }
  }

  function resolveParticleKind(fxType, idx, withHearts) {
    if (withHearts && idx % 4 === 0) return "heart";
    if (fxType === "fire") {
      return idx % 2 === 0 ? "organic_flame" : "ember";
    }
    if (fxType === "water") {
      return idx % 2 === 0 ? "bubble" : "droplet";
    }
    if (fxType === "water_moon") {
      return idx % 3 === 0 ? "bubble" : (idx % 3 === 1 ? "droplet" : "crescent");
    }
    if (fxType === "electro") {
      return idx % 2 === 0 ? "lightning" : "plasma";
    }
    if (fxType === "celestial_balance") {
      return idx % 3 === 0 ? "sun" : (idx % 3 === 1 ? "crescent" : "feather");
    }
    return idx % 2 === 0 ? "star" : "orb";
  }

  function spawnEmote(kind) {
    var def = activeMascotDef();
    var pal = activePalette(def);
    var fxType = def && def.fxType;
    var resolvedKind = kind;
    if (kind === "zzz") {
      if (fxType === "water_moon" || fxType === "water") resolvedKind = "sleep_bubble";
      else if (fxType === "electro") resolvedKind = "sleep_bolt";
      else if (fxType === "celestial_balance") resolvedKind = "sleep_moon";
      else if (fxType === "fire") resolvedKind = "sleep_ember";
    } else if (kind === "sparkle" && fxType) {
      if (fxType === "electro") resolvedKind = "bolt_emote";
      else if (fxType === "water_moon" || fxType === "water") resolvedKind = "bubble_emote";
      else if (fxType === "fire") resolvedKind = "fire_emote";
      else resolvedKind = "sun_emote";
    }
    emotes.push({
      kind: resolvedKind,
      x: mascot.x + (kind === "zzz" ? 13 : (Math.random() - 0.5) * 14),
      y: mascot.y - 26,
      vx: kind === "zzz" ? 8 : (Math.random() - 0.5) * 10,
      vy: kind === "zzz" ? -16 : -24,
      life: 0,
      maxLife: kind === "zzz" ? 1.55 : 1.18,
      color: kind === "heart" ? "#ff92be" : (kind === "alert" ? "#ffd06b" : pal.accent)
    });
    if (emotes.length > 10) emotes.shift();
  }

  function spawnBurst(x, y, count, withHearts) {
    var def = activeMascotDef();
    var pal = activePalette(def);
    var fxType = def && def.fxType;
    for (var i = 0; i < count; i++) {
      var ang = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.45;
      var spd = (fxType === "electro" ? 42 : 28) + Math.random() * 66;
      bursts.push({
        x: x + (Math.random() - 0.5) * 10,
        y: y + (Math.random() - 0.5) * 10,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd - (fxType === "water_moon" ? 26 : 16),
        size: 3.0 + Math.random() * 3.4,
        rot: ang,
        life: 0,
        maxLife: 0.72 + Math.random() * 0.52,
        color: pal.spark[i % pal.spark.length],
        kind: resolveParticleKind(fxType, i, withHearts)
      });
    }
    if (bursts.length > 72) bursts.splice(0, bursts.length - 72);
  }

  function spawnRipple(x, y, maxRadius) {
    var def = activeMascotDef();
    var pal = activePalette(def);
    ripples.push({
      x: x,
      y: y,
      r: 5,
      maxR: maxRadius || 30,
      life: 0,
      maxLife: 0.58,
      color: def && def.fxType === "electro" ? pal.accent : pal.mid,
      style: (def && def.fxType) || "default"
    });
    if (ripples.length > 8) ripples.shift();
  }

  function seedAmbient() {
    ambient.length = 0;
    for (var i = 0; i < 9; i++) {
      ambient.push({
        x: Math.random() * W,
        y: 80 + Math.random() * Math.max(120, H - 90),
        vx: (Math.random() - 0.5) * 12,
        vy: -(8 + Math.random() * 14),
        phase: Math.random() * Math.PI * 2,
        size: 1.8 + Math.random() * 2.6,
        alpha: 0.25 + Math.random() * 0.4
      });
    }
  }

  function clearAction() {
    mascot.actionType = "";
    mascot.actionTime = 0;
    mascot.actionDur = 0;
    mascot.actionPhaseFired = false;
  }

  var PLAY_CYCLE = ["celebrate", "elemental_cast", "sneeze", "affection"];

  function spawnDirectionalSpray(x, y, dirX, count) {
    var def = activeMascotDef();
    var pal = activePalette(def);
    var fxType = def && def.fxType;
    var mouthX = x + dirX * 3.5;
    var mouthY = y + 5.5;
    var baseAng = dirX >= 0 ? 0.08 : Math.PI - 0.08;
    for (var i = 0; i < count; i++) {
      var spread = (Math.random() - 0.5) * 0.48;
      var ang = baseAng + spread;
      var spd = 58 + Math.random() * 105;
      bursts.push({
        x: mouthX + (Math.random() - 0.5) * 3.0,
        y: mouthY + (Math.random() - 0.5) * 3.0,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd - 10,
        size: 3.0 + Math.random() * 3.0,
        rot: ang,
        life: 0,
        maxLife: 0.58 + Math.random() * 0.42,
        color: pal.spark[i % pal.spark.length],
        kind: resolveParticleKind(fxType, i, false)
      });
    }
    if (bursts.length > 72) bursts.splice(0, bursts.length - 72);
  }

  function triggerAction(type) {
    if (!type || type === "idle") {
      mascot.actionType = "";
      mascot.actionTime = 0;
      mascot.actionDur = 0;
      mascot.actionPhaseFired = false;
      wakeUp(false);
      startGlide();
      return;
    }

    if (type === "sleep") {
      mascot.actionType = "";
      mascot.actionTime = 0;
      mascot.actionDur = 0;
      mascot.actionPhaseFired = false;
      mascot.happy = 0;
      mascot.startled = 0;
      mascot.fsm = "SLEEP";
      mascot.idleTime = SLEEP_IDLE_SEC;
      mascot.zzzTimer = 0.35;
      return;
    }

    wakeUp(false);
    mascot.actionType = type;
    mascot.actionTime = 0;
    mascot.actionPhaseFired = false;

    if (type === "celebrate") {
      mascot.actionDur = 1.38;
      mascot.happy = Math.max(mascot.happy, 1.5);
      mascot.spin = 1.0;
      mascot.spinDir = mascot.yaw >= 0 ? 1 : -1;
      mascot.vy -= 48;
      mascot.turnBounce = 0.34;
      spawnBurst(mascot.x, mascot.y, 14, false);
      spawnEmote("music");
    } else if (type === "affection") {
      mascot.actionDur = 1.55;
      mascot.happy = Math.max(mascot.happy, 1.6);
      mascot.vy -= 26;
      mascot.turnBounce = 0.24;
      spawnBurst(mascot.x, mascot.y, 10, true);
      spawnEmote("heart");
    } else if (type === "sneeze") {
      mascot.actionDur = 1.12;
      mascot.vx *= 0.32;
      mascot.vy *= 0.32;
    } else if (type === "elemental_cast") {
      mascot.actionDur = 1.68;
      mascot.vx *= 0.25;
      mascot.vy *= 0.25;
      spawnRipple(mascot.x, mascot.y, 24);
    } else if (type === "startle") {
      mascot.actionDur = 0.90;
      mascot.startled = 0.90;
      mascot.vy -= 66;
      mascot.turnBounce = 0.36;
      spawnEmote("alert");
      spawnRipple(mascot.x, mascot.y, 36);
      spawnBurst(mascot.x, mascot.y, 10, false);
    } else {
      mascot.actionType = "";
      mascot.actionDur = 0;
    }
  }

  function callMascotTo(x, y, withPlaySpin) {
    wakeUp(false);
    if (withPlaySpin) {
      var act = PLAY_CYCLE[mascot.playCycleIdx % PLAY_CYCLE.length];
      mascot.playCycleIdx = (mascot.playCycleIdx + 1) % PLAY_CYCLE.length;
      if (act === "sneeze" || act === "elemental_cast") {
        triggerAction(act);
        return;
      }
      triggerAction(act);
    }
    var b = getFlightBounds();
    mascot.tx = clamp(x, b.minX, b.maxX);
    mascot.ty = clamp(y, b.minY, b.maxY);
    mascot.fsm = "SUMMONED";
    mascot.fsmTimer = 4.6;
    spawnRipple(mascot.tx, mascot.ty);
  }

  function update(dt) {
    var step = dt * SPEED;
    timeSec += step;

    if (mascot.turnCooldown > 0) mascot.turnCooldown = Math.max(0, mascot.turnCooldown - step);
    if (mascot.turnBounce > 0) mascot.turnBounce = Math.max(0, mascot.turnBounce - step * 2.2);
    if (mascot.happy > 0) mascot.happy = Math.max(0, mascot.happy - step);
    if (mascot.spin > 0) mascot.spin = Math.max(0, mascot.spin - step * 1.45);
    if (mascot.startled > 0) mascot.startled = Math.max(0, mascot.startled - step);
    if (mascot.petCooldown > 0) mascot.petCooldown = Math.max(0, mascot.petCooldown - step);

    mascot.nextBlink -= step;
    if (mascot.nextBlink <= 0) {
      mascot.blink = 0.15;
      if (mascot.doubleBlinkPending) {
        mascot.doubleBlinkPending = false;
        mascot.nextBlink = 0.26;
      } else {
        mascot.nextBlink = 2.6 + Math.random() * 3.2;
      }
    }
    if (mascot.blink > 0) mascot.blink = Math.max(0, mascot.blink - step);

    if (mascot.actionType) {
      mascot.actionTime += step;
      mascot.idleTime = 0;

      if (mascot.actionType === "sneeze" && !mascot.actionPhaseFired && mascot.actionTime >= 0.42) {
        mascot.actionPhaseFired = true;
        var sDir = mascot.yaw >= 0 ? 1 : -1;
        mascot.vx -= sDir * 78;
        mascot.vy -= 28;
        mascot.turnBounce = 0.32;
        spawnDirectionalSpray(mascot.x, mascot.y, sDir, 14);
        spawnRipple(mascot.x + sDir * 5.5, mascot.y + 5.5, 19);
        spawnEmote("sparkle");
      } else if (mascot.actionType === "elemental_cast" && !mascot.actionPhaseFired && mascot.actionTime >= 0.48) {
        mascot.actionPhaseFired = true;
        mascot.vy -= 44;
        mascot.happy = Math.max(mascot.happy, 1.25);
        mascot.turnBounce = 0.36;
        spawnRipple(mascot.x, mascot.y, 46);
        spawnRipple(mascot.x, mascot.y, 28);
        spawnBurst(mascot.x, mascot.y, 18, false);
        spawnEmote("sparkle");
      } else if (mascot.actionType === "affection" && !mascot.actionPhaseFired && mascot.actionTime >= 0.72) {
        mascot.actionPhaseFired = true;
        spawnEmote("heart");
      }

      if (mascot.actionTime >= mascot.actionDur) {
        mascot.actionType = "";
        mascot.actionTime = 0;
        mascot.actionDur = 0;
        mascot.actionPhaseFired = false;
      }
    }

    if (!mascot.dragging && !mascot.actionType && mascot.happy <= 0 && mascot.fsm !== "SUMMONED") {
      if (isBotRunning() || isOverlayOpen()) {
        wakeUp(false);
      } else {
        mascot.idleTime += step;
        if (mascot.idleTime >= SLEEP_IDLE_SEC && mascot.fsm !== "SLEEP") {
          mascot.fsm = "SLEEP";
          mascot.zzzTimer = 0.35;
        }
      }
    }

    var steerVx = 0;
    if (!mascot.dragging) {
      if (mascot.fsm === "SLEEP") {
        var sleepVx = Math.cos(timeSec * 0.55) * 6;
        var sleepVy = Math.sin(timeSec * 1.15) * 9;
        mascot.vx += (sleepVx - mascot.vx) * Math.min(1, step * 2.4);
        mascot.vy += (sleepVy - mascot.vy) * Math.min(1, step * 2.4);
        mascot.x += mascot.vx * step;
        mascot.y += mascot.vy * step;
        mascot.zzzTimer -= step;
        if (mascot.zzzTimer <= 0) {
          spawnEmote("zzz");
          mascot.zzzTimer = 2.2 + Math.random() * 0.8;
        }
      } else if (mascot.actionType === "sneeze" || mascot.actionType === "elemental_cast") {
        var actDamp = Math.pow(0.08, step);
        mascot.vx *= actDamp;
        mascot.vy *= actDamp;
        mascot.x += mascot.vx * step;
        mascot.y += mascot.vy * step;
      } else if (mascot.fsm === "HOVER") {
        mascot.fsmTimer -= step;
        var hovVx = Math.cos(timeSec * 0.9) * 7;
        var hovVy = Math.sin(timeSec * 1.9) * 12;
        mascot.vx += (hovVx - mascot.vx) * Math.min(1, step * 3.2);
        mascot.vy += (hovVy - mascot.vy) * Math.min(1, step * 3.2);
        mascot.x += mascot.vx * step;
        mascot.y += mascot.vy * step;
        if (mascot.fsmTimer <= 0) {
          if (!mascot.actionType && !isBotRunning() && !isOverlayOpen() && Math.random() < 0.14) {
            triggerAction(Math.random() < 0.55 ? "sneeze" : "affection");
          }
          startGlide();
        }
      } else {
        mascot.fsmTimer -= step;
        var dx = mascot.tx - mascot.x, dy = mascot.ty - mascot.y;
        var dist = Math.hypot(dx, dy);

        if (mascot.fsm === "SUMMONED" && dist < 18) {
          mascot.happy = Math.max(mascot.happy, 1.25);
          mascot.turnBounce = 0.28;
          spawnBurst(mascot.x, mascot.y, 8, false);
          spawnEmote("music");
          startHover();
        } else if (mascot.fsm === "GLIDE" && (dist < 20 || mascot.fsmTimer <= 0)) {
          startHover();
        } else {
          var defMotion = activeMascotDef();
          var profile = defMotion && defMotion.motionProfile;
          var isSummon = mascot.fsm === "SUMMONED";
          var pull = isSummon ? 2.5 : (profile === "electro_zip" ? 1.38 : 0.92);
          var maxSpd = isSummon ? 215 : (profile === "electro_zip" ? 96 : (profile === "crab_scurry" ? 58 : 68));
          var speedMag = Math.min(maxSpd, dist * pull);
          var dirX = dist > 1 ? dx / dist : 0;
          var dirY = dist > 1 ? dy / dist : 0;

          var arc = isSummon ? 0 : Math.min(1, dist / 140) * (profile === "crab_scurry" ? 0.16 : 0.34) * mascot.curveSign;
          var desiredVx = (dirX - dirY * arc) * speedMag;
          var desiredVy = (dirY + dirX * arc) * speedMag;
          steerVx = desiredVx;

          var waveVx = profile === "crab_scurry"
            ? Math.sin(timeSec * 4.2) * 10
            : Math.cos(timeSec * 0.95) * 8;
          var waveVy = profile === "pendulum_scale"
            ? Math.sin(timeSec * 1.45) * 9
            : Math.sin(timeSec * 1.85) * 13;
          var damp = Math.min(1, step * (isSummon ? 5.2 : 2.8));
          mascot.vx += ((desiredVx + waveVx) - mascot.vx) * damp;
          mascot.vy += ((desiredVy + waveVy) - mascot.vy) * damp;
          mascot.x += mascot.vx * step;
          mascot.y += mascot.vy * step;
        }
      }

      var b = getFlightBounds();
      if (mascot.x < b.minX) { mascot.x = b.minX; mascot.vx = Math.abs(mascot.vx) * 0.5; }
      if (mascot.x > b.maxX) { mascot.x = b.maxX; mascot.vx = -Math.abs(mascot.vx) * 0.5; }
      if (mascot.y < b.minY) { mascot.y = b.minY; mascot.vy = Math.abs(mascot.vy) * 0.5; }
      if (mascot.y > b.maxY) { mascot.y = b.maxY; mascot.vy = -Math.abs(mascot.vy) * 0.5; }
    } else {
      steerVx = mascot.vx;
    }

    var turnThreshold = mascot.dragging ? 16 : 22;
    if (Math.abs(steerVx) > turnThreshold && mascot.turnCooldown <= 0) {
      var wantYaw = steerVx >= 0 ? 1 : -1;
      if (wantYaw !== mascot.targetYaw) {
        mascot.targetYaw = wantYaw;
        mascot.turnCooldown = 0.48;
        mascot.turnBounce = 0.24;
      }
    }
    mascot.yaw += (mascot.targetYaw - mascot.yaw) * Math.min(1, step * 5.0);

    var targetTilt = clamp(mascot.vx * 0.0016, -0.24, 0.24);
    if (mascot.fsm === "SLEEP") {
      targetTilt = Math.sin(timeSec * 0.9) * 0.07;
    } else if (mascot.actionType === "affection") {
      targetTilt = Math.sin(mascot.actionTime * 7.5) * 0.16;
    } else if (mascot.actionType === "sneeze" && mascot.actionTime < 0.42) {
      targetTilt = Math.sin(mascot.actionTime * 52) * 0.09;
    } else if (mascot.actionType === "startle" && mascot.actionTime < 0.36) {
      targetTilt = Math.sin(mascot.actionTime * 60) * 0.12;
    }
    mascot.tilt += (targetTilt - mascot.tilt) * Math.min(1, step * 9);

    var targetHeadTilt = mascot.fsm === "HOVER"
      ? Math.sin(timeSec * 1.4) * 0.09
      : (mascot.fsm === "SLEEP" ? 0.14 : 0);
    if (mascot.actionType === "affection") {
      targetHeadTilt = Math.sin(mascot.actionTime * 9.5) * 0.22;
    } else if (mascot.actionType === "sneeze") {
      var sDirTilt = mascot.yaw >= 0 ? 1 : -1;
      if (mascot.actionTime < 0.42) {
        targetHeadTilt = -sDirTilt * 0.22;
      } else if (mascot.actionTime < 0.78) {
        targetHeadTilt = sDirTilt * 0.26;
      }
    }
    mascot.headTilt += (targetHeadTilt - mascot.headTilt) * Math.min(1, step * 6);

    var targetSX = 1.0, targetSY = 1.0;
    if (mascot.dragging) {
      var spNorm = clamp(mascot.dragSpeed / 280, 0, 1);
      targetSX = 1.06 + spNorm * 0.11;
      targetSY = 1.06 - spNorm * 0.08;
    } else if (mascot.actionType === "sneeze") {
      if (mascot.actionTime < 0.42) {
        var inP = mascot.actionTime / 0.42;
        targetSX = 1.0 + inP * 0.18;
        targetSY = 1.0 - inP * 0.15;
      } else {
        var outP = Math.min(1, (mascot.actionTime - 0.42) / 0.35);
        targetSX = 0.84 + outP * 0.16;
        targetSY = 1.22 - outP * 0.22;
      }
    } else if (mascot.actionType === "elemental_cast") {
      if (mascot.actionTime < 0.48) {
        var chP = mascot.actionTime / 0.48;
        targetSX = 1.0 + chP * 0.15;
        targetSY = 1.0 - chP * 0.14;
      } else {
        var relP = Math.min(1, (mascot.actionTime - 0.48) / 0.45);
        var pulse = Math.sin(relP * Math.PI) * 0.16;
        targetSX = 1.0 + pulse * 0.6;
        targetSY = 1.0 + pulse;
      }
    } else if (mascot.actionType === "celebrate") {
      var hopP = mascot.actionDur > 0 ? mascot.actionTime / mascot.actionDur : 0;
      var hopWave = Math.sin(hopP * Math.PI * 6) * 0.12;
      targetSX = 1.0 - hopWave;
      targetSY = 1.0 + hopWave;
    } else if (mascot.actionType === "affection") {
      var afWave = Math.sin(mascot.actionTime * 7.5) * 0.07;
      targetSX = 1.0 + afWave;
      targetSY = 1.0 - afWave * 0.7;
    } else if (mascot.actionType === "startle") {
      var stDecay = Math.max(0, 1 - mascot.actionTime / 0.55);
      targetSX = 1.0 - 0.16 * stDecay;
      targetSY = 1.0 + 0.22 * stDecay;
    } else if (mascot.fsm === "SLEEP") {
      var sleepBreath = Math.sin(timeSec * 1.4);
      targetSX = 1.0 + sleepBreath * 0.045;
      targetSY = 1.0 - sleepBreath * 0.045;
    } else if (mascot.turnBounce > 0) {
      var bWave = Math.sin(mascot.turnBounce * Math.PI * 3.5) * 0.09;
      targetSX = 1 + bWave; targetSY = 1 - bWave;
    } else if (mascot.happy > 0) {
      var hWave = Math.sin(mascot.happy * 10) * 0.055;
      targetSX = 1 - hWave; targetSY = 1 + hWave;
    }
    mascot.squashX += (targetSX - mascot.squashX) * Math.min(1, step * 11);
    mascot.squashY += (targetSY - mascot.squashY) * Math.min(1, step * 11);

    trail[0].x = mascot.x; trail[0].y = mascot.y;
    var segDist = 4.6, breezeX = -mascot.yaw * 18, breezeY = 3.5;
    for (var i = 1; i < TRAIL_LEN; i++) {
      var prev = trail[i - 1], cur = trail[i];
      cur.x += breezeX * step + Math.sin(timeSec * 3.1 + i * 0.55) * 0.32;
      cur.y += breezeY * step + Math.cos(timeSec * 2.5 + i * 0.45) * 0.28;
      var tdx = cur.x - prev.x, tdy = cur.y - prev.y;
      var td = Math.hypot(tdx, tdy) || 0.001;
      cur.x = prev.x + (tdx / td) * segDist;
      cur.y = prev.y + (tdy / td) * segDist;
    }

    for (var a = 0; a < ambient.length; a++) {
      var p = ambient[a];
      p.x += (p.vx + Math.sin(timeSec * 1.2 + p.phase) * 8) * step;
      p.y += p.vy * step;
      if (p.y < 14) { p.y = H + 10; p.x = 18 + Math.random() * Math.max(40, W - 36); }
      if (p.x < -10) p.x = W + 10;
      if (p.x > W + 10) p.x = -10;
    }

    for (var b = bursts.length - 1; b >= 0; b--) {
      var bp = bursts[b];
      bp.life += step;
      if (bp.life >= bp.maxLife) { bursts.splice(b, 1); continue; }
      bp.vx *= 0.96; bp.vy = bp.vy * 0.96 + 14 * step;
      bp.x += bp.vx * step; bp.y += bp.vy * step;
    }

    for (var r = ripples.length - 1; r >= 0; r--) {
      var rp = ripples[r];
      rp.life += step;
      if (rp.life >= rp.maxLife) { ripples.splice(r, 1); continue; }
      rp.r = 4 + (rp.maxR - 4) * (rp.life / rp.maxLife);
    }

    for (var em = emotes.length - 1; em >= 0; em--) {
      var eo = emotes[em];
      eo.life += step;
      if (eo.life >= eo.maxLife) { emotes.splice(em, 1); continue; }
      eo.x += (eo.vx + Math.sin(eo.life * 6) * 6) * step;
      eo.y += eo.vy * step;
    }
  }

  function getExpression() {
    var FM = global.MascotFaceManager;
    function pick(trigger, fallback) {
      return FM && typeof FM.resolveExpression === "function"
        ? FM.resolveExpression(trigger, fallback)
        : fallback;
    }
    if (mascot.dragging) {
      return pick("drag", mascot.dragSpeed > 155 ? "surprised" : "squeezed");
    }
    if (mascot.actionType === "sneeze") {
      if (mascot.actionTime < 0.42) return pick("sneeze", "squeezed");
      return mascot.actionTime < 0.78 ? "surprised" : pick("celebrate", "happy");
    }
    if (mascot.actionType === "elemental_cast") {
      return mascot.actionTime < 0.48 ? pick("elemental_cast", "squeezed") : pick("celebrate", "happy");
    }
    if (mascot.actionType === "celebrate") return pick("celebrate", "happy");
    if (mascot.actionType === "affection") return pick("affection", "happy");
    if (mascot.actionType === "startle" || mascot.startled > 0) return pick("startle", "surprised");
    if (mascot.happy > 0) return pick("affection", "happy");
    if (mascot.fsm === "SLEEP") return pick("sleep", "sleep");
    var idleExpr = pick("normal", "normal");
    if (mascot.blink > 0 && (idleExpr === "normal" || idleExpr === "surprised")) return "blink";
    return idleExpr;
  }

  function buildRenderState(override) {
    return {
      x: override ? override.x : mascot.x,
      y: override ? override.y : mascot.y,
      vx: override ? 0 : mascot.vx,
      vy: override ? 0 : mascot.vy,
      yaw: override ? override.yaw : mascot.yaw,
      tilt: override ? 0 : mascot.tilt,
      headTilt: override ? 0 : mascot.headTilt,
      squashX: override ? 1 : mascot.squashX,
      squashY: override ? 1 : mascot.squashY,
      spin: override ? 0 : mascot.spin,
      spinDir: mascot.spinDir,
      timeSec: override ? 0 : timeSec,
      opacity: OPACITY,
      trail: override ? override.trail : trail,
      actionType: override ? "" : mascot.actionType,
      actionTime: override ? 0 : mascot.actionTime
    };
  }

  /* Data-Driven UI Builder: Auto-generates mascot cards & filter options from Registry */
  function buildMascotPickerUI() {
    var grid = document.querySelector(".mascot-grid");
    if (!grid) return;

    var allMascots = Reg.getAll();
    grid.innerHTML = "";
    for (var i = 0; i < allMascots.length; i++) {
      var m = allMascots[i];
      var btn = document.createElement("button");
      btn.className = "mascot-opt";
      btn.type = "button";
      btn.setAttribute("data-pick-mascot", m.id);
      btn.setAttribute("data-origin", m.originTheme);
      btn.setAttribute("data-group", m.group);

      var av = document.createElement("canvas");
      av.className = "mascot-avatar";
      av.setAttribute("data-avatar", m.id);
      av.width = 64;
      av.height = 64;

      var wrap = document.createElement("span");
      var nm = document.createElement("span");
      nm.className = "mascot-opt-name";
      nm.textContent = m.name;
      var tg = document.createElement("span");
      tg.className = "mascot-opt-tag";
      tg.textContent = m.tag;

      wrap.appendChild(nm);
      wrap.appendChild(tg);
      btn.appendChild(av);
      btn.appendChild(wrap);
      grid.appendChild(btn);
    }

    var mfGrid = document.querySelector("#mascot-filter-backdrop .mf-grid");
    if (mfGrid) {
      var totalCountEl = mfGrid.querySelector('[data-draft-filter="all"] .mf-opt-count');
      if (totalCountEl) {
        totalCountEl.textContent = "Hiển thị toàn bộ " + allMascots.length + " mẫu (10 mẫu/trang)";
      }
      var groupKeys = ["element", "zodiac"];
      for (var g = 0; g < groupKeys.length; g++) {
        var gKey = groupKeys[g];
        var gPets = Reg.getByGroup(gKey);
        if (gPets.length > 0 && !mfGrid.querySelector('[data-draft-filter="' + gKey + '"]')) {
          var gInfo = Reg.GROUPS[gKey];
          var opt = document.createElement("button");
          opt.className = "mf-opt";
          opt.type = "button";
          opt.setAttribute("data-draft-filter", gKey);
          opt.innerHTML =
            '<span class="mf-swatch" style="background:linear-gradient(135deg,#63dcff,#a876e8);"></span>' +
            '<span><span class="mf-opt-name">' + gInfo.label + '</span>' +
            '<span class="mf-opt-count">' + gPets.length + ' mẫu</span></span>';
          mfGrid.appendChild(opt);
        }
      }
    }
  }

  function renderAllAvatars() {
    var nodes = document.querySelectorAll("canvas.mascot-avatar[data-avatar]");
    if (!nodes || !nodes.length) return;

    for (var n = 0; n < nodes.length; n++) {
      var av = nodes[n];
      var id = av.getAttribute("data-avatar");
      var def = Reg.get(id);
      var avCtx = av.getContext("2d");
      if (!avCtx || !def) continue;

      var cfg = def.avatarView || { cx: 32, cy: 33, sc: 0.78, yaw: 0 };
      avCtx.setTransform(1, 0, 0, 1, 0, 0);
      avCtx.clearRect(0, 0, av.width, av.height);
      avCtx.save();
      avCtx.translate(cfg.cx, cfg.cy);
      avCtx.scale(cfg.sc, cfg.sc);
      avCtx.globalAlpha = 1.0;

      var fakeTrail = [];
      for (var i = 0; i < TRAIL_LEN; i++) {
        fakeTrail.push({ x: -cfg.yaw * i * 3.8, y: i * 0.45 });
      }
      var st = buildRenderState({ x: 0, y: 0, yaw: cfg.yaw, trail: fakeTrail });
      try {
        def.draw(avCtx, activePalette(def), "normal", st);
      } catch (err) {
        console.warn("Avatar render error:", id, err);
      }
      avCtx.restore();
    }
  }

  function render() {
    ctx.clearRect(0, 0, W, H);
    ctx.globalAlpha = OPACITY;

    var def = activeMascotDef();
    var pal = activePalette(def);
    var fxType = def && def.fxType;

    for (var a = 0; a < ambient.length; a++) {
      var p = ambient[a];
      var tw = 0.45 + 0.55 * Math.sin(timeSec * 2.5 + p.phase);
      var col = pal.spark[a % pal.spark.length];
      if (fxType === "fire") {
        if (a % 3 === 0) P.drawOrganicFlame(ctx, p.x, p.y, p.size * 1.15, p.alpha * tw * 0.85, Math.sin(timeSec * 2 + p.phase) * 0.25);
        else P.drawGlowingEmber(ctx, p.x, p.y, p.size * 0.78, col, p.alpha * tw * 0.82);
      } else if (fxType === "water_moon" || fxType === "water") {
        P.drawBubble(ctx, p.x, p.y, p.size * 1.15, p.alpha * tw * 0.85);
      } else if (fxType === "electro") {
        if (a % 3 === 0) P.drawLightningBolt(ctx, p.x, p.y, p.size * 2.4, col, p.alpha * tw * 0.8, p.phase);
        else P.drawPlasmaOrb(ctx, p.x, p.y, p.size * 0.75, p.alpha * tw * 0.75);
      } else if (fxType === "celestial_balance") {
        if (a % 2 === 0) P.drawCrescent(ctx, p.x, p.y, p.size * 1.15, col, p.alpha * tw * 0.85, p.phase);
        else P.drawMiniSun(ctx, p.x, p.y, p.size * 0.9, col, p.alpha * tw * 0.8, timeSec);
      } else {
        P.drawStar(ctx, p.x, p.y, p.size * (0.8 + tw * 0.4), col, p.alpha * tw, p.phase);
      }
    }

    for (var r = 0; r < ripples.length; r++) {
      var rp = ripples[r];
      var aR = 1 - rp.life / rp.maxLife;
      P.drawShockwaveRing(ctx, rp.x, rp.y, rp.r, rp.color, aR * 0.68, rp.style);
      if (rp.style === "default") {
        P.drawStar(ctx, rp.x, rp.y, 4.5 * aR, pal.accent, aR * 0.85, timeSec * 2);
      }
    }

    if (mascot.actionType === "elemental_cast" && mascot.actionTime < 0.48) {
      var chargeProg = mascot.actionTime / 0.48;
      var ringR = Math.max(8, 42 * (1 - chargeProg * 0.65));
      P.drawShockwaveRing(ctx, mascot.x, mascot.y, ringR, pal.accent, (0.35 + chargeProg * 0.55) * OPACITY, fxType || "default");
    }

    if (def) {
      try {
        def.draw(ctx, pal, getExpression(), buildRenderState(null));
      } catch (err) {
        console.warn("Mascot render error:", def.id, err);
      }
    }

    if (mascot.fsm === "SLEEP" && !mascot.dragging && typeof P.drawSleepBubble === "function") {
      var breath = Math.sin(timeSec * 1.4);
      var bubR = 2.6 + (breath + 1) * 2.15;
      var sideSign = mascot.yaw >= 0 ? 1 : -1;
      P.drawSleepBubble(
        ctx,
        mascot.x + sideSign * 8.5,
        mascot.y + 1.5 - (breath + 1) * 0.75,
        bubR,
        OPACITY * 0.88
      );
    }

    for (var b = 0; b < bursts.length; b++) {
      var bp = bursts[b];
      var alpha = 1 - bp.life / bp.maxLife;
      if (bp.kind === "heart") P.drawHeart(ctx, bp.x, bp.y, bp.size * 1.35, bp.color, alpha);
      else if (bp.kind === "organic_flame") P.drawOrganicFlame(ctx, bp.x, bp.y, bp.size * 1.25, alpha, bp.rot * 0.25);
      else if (bp.kind === "ember") P.drawGlowingEmber(ctx, bp.x, bp.y, bp.size * 0.85, bp.color, alpha);
      else if (bp.kind === "bubble") P.drawBubble(ctx, bp.x, bp.y, bp.size * 1.15, alpha * 0.95);
      else if (bp.kind === "droplet") P.drawWaterDrop(ctx, bp.x, bp.y, bp.size * 0.95, bp.color, alpha, Math.atan2(bp.vy, bp.vx) + Math.PI * 0.5);
      else if (bp.kind === "crescent") P.drawCrescent(ctx, bp.x, bp.y, bp.size * 1.15, bp.color, alpha, bp.rot + bp.life * 2.2);
      else if (bp.kind === "lightning") P.drawLightningBolt(ctx, bp.x, bp.y, bp.size * 2.8, bp.color, alpha, bp.rot);
      else if (bp.kind === "plasma") P.drawPlasmaOrb(ctx, bp.x, bp.y, bp.size * 0.82, alpha);
      else if (bp.kind === "sun") P.drawMiniSun(ctx, bp.x, bp.y, bp.size * 0.95, bp.color, alpha, bp.life * 3.0);
      else if (bp.kind === "feather") P.drawFeather(ctx, bp.x, bp.y, bp.size * 2.2, bp.color, alpha, bp.rot + Math.sin(bp.life * 6) * 0.5);
      else if (bp.kind === "star") P.drawStar(ctx, bp.x, bp.y, bp.size * 1.5, bp.color, alpha, bp.life * 4);
      else {
        ctx.save();
        ctx.globalAlpha = alpha;
        ctx.fillStyle = bp.color;
        ctx.beginPath(); ctx.arc(bp.x, bp.y, bp.size * 0.75, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }
    }

    for (var em = 0; em < emotes.length; em++) {
      var eo = emotes[em];
      var t = eo.life / eo.maxLife;
      var fade = t < 0.2 ? t / 0.2 : (1 - (t - 0.2) / 0.8);
      if (eo.kind === "heart") P.drawHeart(ctx, eo.x, eo.y, 6.2 * (0.85 + t * 0.25), eo.color, fade * 0.95);
      else if (eo.kind === "music") P.drawMusicNote(ctx, eo.x, eo.y, 7.5, eo.color, fade * 0.95);
      else if (eo.kind === "sleep_bubble") P.drawBubble(ctx, eo.x, eo.y, 4.0 + t * 2.8, fade * 0.85);
      else if (eo.kind === "sleep_bolt") P.drawLightningBolt(ctx, eo.x, eo.y, 8.2, pal.mid, fade * 0.82, -0.5);
      else if (eo.kind === "sleep_moon") P.drawCrescent(ctx, eo.x, eo.y, 4.6, pal.accent, fade * 0.82, -0.3);
      else if (eo.kind === "sleep_ember") P.drawGlowingEmber(ctx, eo.x, eo.y, 3.4, pal.accent, fade * 0.84);
      else if (eo.kind === "fire_emote") {
        P.drawOrganicFlame(ctx, eo.x, eo.y, 6.2, fade, 0.12);
        P.drawGlowingEmber(ctx, eo.x + 8, eo.y - 3, 2.8, pal.accent, fade * 0.9);
      } else if (eo.kind === "bubble_emote") {
        P.drawBubble(ctx, eo.x, eo.y, 5.8, fade);
        P.drawCrescent(ctx, eo.x + 8, eo.y - 3, 4.0, pal.accent, fade * 0.9, -0.2);
      } else if (eo.kind === "bolt_emote") {
        P.drawLightningBolt(ctx, eo.x, eo.y, 11, pal.accent, fade, -0.4);
        P.drawPlasmaOrb(ctx, eo.x + 8, eo.y + 2, 3.2, fade * 0.9);
      } else if (eo.kind === "sun_emote") {
        P.drawMiniSun(ctx, eo.x, eo.y, 5.2, pal.accent, fade, eo.life * 2.5);
        P.drawFeather(ctx, eo.x - 8, eo.y + 3, 7.5, "#ffffff", fade * 0.9, 0.4);
      } else if (eo.kind === "alert") {
        ctx.save();
        ctx.globalAlpha = fade;
        ctx.fillStyle = "#ffd06b";
        ctx.font = "800 15px 'Segoe UI', sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("!", eo.x, eo.y);
        ctx.restore();
      } else if (eo.kind === "sparkle") {
        P.drawStar(ctx, eo.x, eo.y, 6.8, eo.color, fade, eo.life * 2.5);
        P.drawStar(ctx, eo.x - 8, eo.y + 4, 3.6, pal.mid, fade * 0.85, -eo.life * 3);
        P.drawStar(ctx, eo.x + 8, eo.y - 3, 3.8, "#ffffff", fade * 0.85, eo.life * 3);
      } else if (eo.kind === "zzz") {
        P.drawZzzGlyph(ctx, eo.x, eo.y, 5.2 + t * 3.0, pal.core, fade * 0.72);
      }
    }
  }

  function tick(ts) {
    if (!isActive()) { stopLoop(); return; }
    syncCanvasSize();
    if (!lastTs) lastTs = ts;
    var dt = Math.min(0.05, Math.max(0.001, (ts - lastTs) / 1000));
    lastTs = ts;
    update(dt);
    render();
    rafId = requestAnimationFrame(tick);
  }

  function startLoop() {
    if (rafId !== null || !isActive()) return;
    syncCanvasSize();
    if (ambient.length === 0) seedAmbient();
    lastTs = 0;
    rafId = requestAnimationFrame(tick);
  }

  function stopLoop() {
    if (rafId !== null) { cancelAnimationFrame(rafId); rafId = null; }
    mascot.dragging = false;
    if (shell.classList.contains("mascot-hover")) shell.classList.remove("mascot-hover");
    if (shell.classList.contains("mascot-dragging")) shell.classList.remove("mascot-dragging");
  }

  function syncLoopState() {
    if (isActive()) startLoop();
    else stopLoop();
  }

  function toLocalPoint(e) {
    var rect = shell.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  }

  function isBlockedTarget(target) {
    return !!(target && target.closest && target.closest(INTERACTIVE_SELECTOR));
  }

  shell.addEventListener("pointerdown", function (e) {
    if (e.button !== 0 || !isActive() || isOverlayOpen()) return;
    if (isBlockedTarget(e.target)) return;
    var pt = toLocalPoint(e);
    if (Math.hypot(pt.x - mascot.x, pt.y - mascot.y) <= HIT_RADIUS) {
      wakeUp(false);
      clearAction();
      mascot.dragging = true; mascot.dragMoved = false; mascot.dragSpeed = 0;
      mascot.dragStartX = pt.x; mascot.dragStartY = pt.y;
      mascot.dragOffX = mascot.x - pt.x; mascot.dragOffY = mascot.y - pt.y;
      mascot.vx = 0; mascot.vy = 0;
      shell.classList.add("mascot-dragging");
      e.preventDefault();
    } else {
      pendingCall = { x: pt.x, y: pt.y };
    }
  });

  window.addEventListener("pointermove", function (e) {
    if (!isActive() || isOverlayOpen()) return;
    var pt = toLocalPoint(e);
    if (mascot.dragging) {
      var prevX = mascot.x, prevY = mascot.y, bDrag = getFlightBounds();
      mascot.x = clamp(pt.x + mascot.dragOffX, bDrag.minX, bDrag.maxX);
      mascot.y = clamp(pt.y + mascot.dragOffY, bDrag.minY, bDrag.maxY);
      mascot.vx = clamp((mascot.x - prevX) * 28, -360, 360);
      mascot.vy = clamp((mascot.y - prevY) * 28, -360, 360);
      mascot.dragSpeed = Math.hypot(mascot.vx, mascot.vy);
      if (Math.hypot(pt.x - mascot.dragStartX, pt.y - mascot.dragStartY) > 6) mascot.dragMoved = true;
      if (Math.random() < 0.35) spawnBurst(mascot.x, mascot.y, 1, false);
      return;
    }
    if (pendingCall && Math.hypot(pt.x - pendingCall.x, pt.y - pendingCall.y) > 6) pendingCall = null;
    var nearMascot = !isBlockedTarget(e.target) && Math.hypot(pt.x - mascot.x, pt.y - mascot.y) <= HIT_RADIUS;
    if (nearMascot) {
      if (!shell.classList.contains("mascot-hover")) shell.classList.add("mascot-hover");
      if (mascot.lastHoverX > -500 && mascot.petCooldown <= 0) {
        mascot.petAccum += Math.hypot(pt.x - mascot.lastHoverX, pt.y - mascot.lastHoverY);
        if (mascot.petAccum > 58) {
          mascot.petAccum = 0;
          mascot.petCooldown = 1.15;
          triggerAction("affection");
        }
      }
      mascot.lastHoverX = pt.x;
      mascot.lastHoverY = pt.y;
    } else {
      mascot.lastHoverX = -999;
      mascot.petAccum = 0;
      if (shell.classList.contains("mascot-hover")) shell.classList.remove("mascot-hover");
    }
  });

  function releasePointer(e) {
    if (mascot.dragging) {
      mascot.dragging = false; mascot.dragSpeed = 0;
      shell.classList.remove("mascot-dragging");
      if (!mascot.dragMoved) {
        var now = Date.now(), isDoubleTap = now - mascot.lastTapMs < 420;
        mascot.lastTapMs = now;
        triggerAction(isDoubleTap ? "celebrate" : "affection");
      } else {
        mascot.fsm = "GLIDE"; mascot.fsmTimer = 2.0; mascot.turnBounce = 0.3;
        mascot.happy = Math.max(mascot.happy, 0.85);
        spawnBurst(mascot.x, mascot.y, 6, false);
      }
      return;
    }
    if (pendingCall && e && e.type === "pointerup") {
      var selectedText = window.getSelection ? String(window.getSelection()).trim() : "";
      if (!selectedText && !isOverlayOpen()) callMascotTo(pendingCall.x, pendingCall.y, false);
    }
    pendingCall = null;
  }

  window.addEventListener("pointerup", releasePointer);
  window.addEventListener("pointercancel", releasePointer);

  if (btnPlay) {
    btnPlay.addEventListener("click", function () {
      if (!isActive()) return;
      btnPlay.classList.remove("pulse");
      void btnPlay.offsetWidth;
      btnPlay.classList.add("pulse");
      var bPlay = getFlightBounds();
      var targetX = bPlay.minX + (bPlay.maxX - bPlay.minX) * (0.18 + Math.random() * 0.64);
      var targetY = bPlay.minY + (bPlay.maxY - bPlay.minY) * (0.18 + Math.random() * 0.64);
      callMascotTo(targetX, targetY, true);
    });
  }

  if (typeof MutationObserver !== "undefined") {
    new MutationObserver(function (mutations) {
      syncLoopState();
      for (var i = 0; i < mutations.length; i++) {
        var attr = mutations[i].attributeName;
        if (attr === "data-theme" || attr === "data-mascot-tint") {
          renderAllAvatars();
          break;
        }
      }
      if (isActive()) {
        wakeUp(false);
        mascot.turnBounce = 0.28;
        spawnBurst(mascot.x, mascot.y, 10, false);
      }
    }).observe(root, {
      attributes: true,
      attributeFilter: ["data-theme", "data-mascots", "data-mascot-id", "data-mascot-tint"]
    });

    var lastIsMini = shell.classList.contains("is-mini"), lastRunning = isBotRunning();
    new MutationObserver(function () {
      var nowMini = shell.classList.contains("is-mini"), nowRunning = isBotRunning();
      if (nowMini === lastIsMini && nowRunning === lastRunning) return;
      lastIsMini = nowMini; lastRunning = nowRunning;
      syncCanvasSize(); clampMascotToBounds(); syncLoopState();
      if (nowRunning) wakeUp(true);
    }).observe(shell, { attributes: true, attributeFilter: ["class", "data-running"] });

    new MutationObserver(syncLoopState).observe(document.body, {
      attributes: true, attributeFilter: ["class"]
    });

    var catchStreak = 0;
    if (counterPill) {
      new MutationObserver(function () {
        if (isActive() && counterPill.classList.contains("pop-anim")) {
          catchStreak += 1;
          var isCombo = catchStreak % 5 === 0;
          if (isCombo) {
            triggerAction("elemental_cast");
            spawnBurst(mascot.x, mascot.y, 12, true);
          } else {
            triggerAction("celebrate");
            spawnRipple(mascot.x, mascot.y, 32);
          }
        }
      }).observe(counterPill, { attributes: true, attributeFilter: ["class"] });
    }
  }

  window.addEventListener("af:bite", function () {
    if (!isActive()) return;
    triggerAction("startle");
  });

  window.addEventListener("af:face-changed", function () {
    renderAllAvatars();
    if (isActive()) {
      mascot.turnBounce = 0.24;
    }
  });

  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(function () { syncCanvasSize(); syncLoopState(); }).observe(shell);
  }
  window.addEventListener("resize", function () { syncCanvasSize(); syncLoopState(); });
  document.addEventListener("visibilitychange", syncLoopState);

  buildMascotPickerUI();
  syncCanvasSize();
  seedAmbient();
  startGlide();
  global.MascotActions = {
    trigger: triggerAction,
    list: ["idle", "celebrate", "affection", "sneeze", "elemental_cast", "startle", "sleep"]
  };

  renderAllAvatars();
  syncLoopState();
})(window);