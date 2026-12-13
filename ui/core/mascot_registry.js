(function (global) {
  "use strict";

  var _mascots = [];
  var _map = {};

  var GROUPS = {
    classic: { id: "classic", label: "Cơ bản (6 chủ đề)", order: 1 },
    element: { id: "element", label: "Tinh Linh Nguyên Tố", order: 2 },
    zodiac:  { id: "zodiac",  label: "12 Cung Hoàng Đạo", order: 3 }
  };

  var PALETTES = {
    firefly: {
      core: "#eefbff", mid: "#7ae6ff", deep: "#4d88ff", accent: "#fff1a8",
      patch: "#284078", blush: "rgba(255, 160, 198, 0.56)", eye: "#1b2d5a",
      glow: "rgba(99, 220, 255, 0.42)", spark: ["#fff5b8", "#9ef0ff", "#d4c4ff"]
    },
    sunset: {
      core: "#fff9e8", mid: "#ffca80", deep: "#ef7e76", accent: "#ffeaa6",
      patch: "#613046", blush: "rgba(255, 130, 140, 0.56)", eye: "#4a2234",
      glow: "rgba(255, 184, 112, 0.44)", spark: ["#fff2b8", "#ffbe76", "#ff968a"]
    },
    pearl: {
      core: "#f0ffff", mid: "#7af0e8", deep: "#b58cff", accent: "#fff3c4",
      patch: "#23526e", blush: "rgba(255, 164, 210, 0.52)", eye: "#163a52",
      glow: "rgba(108, 234, 226, 0.42)", spark: ["#d4fdff", "#88f4ec", "#d8b4ff"]
    },
    sakura_night: {
      core: "#fff5f9", mid: "#fabcd6", deep: "#e37aa8", accent: "#ffe9a8",
      patch: "#632d4b", blush: "rgba(255, 134, 180, 0.58)", eye: "#4d213b",
      glow: "rgba(244, 158, 192, 0.44)", spark: ["#ffe6f2", "#fab4d2", "#fff0b8"]
    },
    moon_smoke: {
      core: "#fcf4ff", mid: "#e6b4f8", deep: "#9a6ee2", accent: "#fff2be",
      patch: "#472c6b", blush: "rgba(255, 150, 206, 0.54)", eye: "#331d52",
      glow: "rgba(234, 168, 240, 0.44)", spark: ["#fff2ff", "#eab0f8", "#fff0b5"]
    },
    lavender_mist: {
      core: "#fff8fd", mid: "#f4b8df", deep: "#b592f2", accent: "#ffe89e",
      patch: "#523d6e", blush: "rgba(255, 146, 198, 0.56)", eye: "#3a2852",
      glow: "rgba(242, 170, 216, 0.44)", spark: ["#ffe8f6", "#f4b4dc", "#d6bcff"]
    }
  };

  var THEME_DEFAULT_MASCOT = {
    firefly: "dragon",
    sunset: "crane",
    pearl: "jellyfish",
    sakura_night: "kitsune",
    moon_smoke: "smoke_cat",
    lavender_mist: "cloud_panda"
  };

  global.MascotRegistry = {
    GROUPS: GROUPS,
    PALETTES: PALETTES,
    THEME_DEFAULT_MASCOT: THEME_DEFAULT_MASCOT,

    registerPalette: function (themeId, paletteObj) {
      if (themeId && paletteObj) {
        PALETTES[themeId] = paletteObj;
      }
    },

    register: function (def) {
      if (!def || !def.id || typeof def.draw !== "function") return;
      if (_map[def.id]) {
        _map[def.id] = def;
        for (var i = 0; i < _mascots.length; i++) {
          if (_mascots[i].id === def.id) {
            _mascots[i] = def;
            break;
          }
        }
        return;
      }
      def.group = def.group || "classic";
      def.originTheme = def.originTheme || "firefly";
      def.tag = def.tag || "Tinh linh";
      def.avatarView = def.avatarView || { cx: 32, cy: 33, sc: 0.78, yaw: 0 };
      _map[def.id] = def;
      _mascots.push(def);
    },

    get: function (id) {
      return _map[id] || null;
    },

    getAll: function () {
      return _mascots.slice();
    },

    getValidIds: function () {
      return ["auto"].concat(_mascots.map(function (m) { return m.id; }));
    },

    getByGroup: function (groupId) {
      if (!groupId || groupId === "all") return _mascots.slice();
      return _mascots.filter(function (m) {
        return m.group === groupId || m.originTheme === groupId;
      });
    }
  };
})(window);