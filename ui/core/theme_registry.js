(function (global) {
  "use strict";

  var _themes = [];
  var _map = {};

  var GROUPS = {
    classic: { id: "classic", label: "Cơ bản", order: 1 },
    zodiac:  { id: "zodiac",  label: "Cung Hoàng Đạo", order: 2 },
    element: { id: "element", label: "Nguyên Tố", order: 3 }
  };

  function register(def) {
    if (!def || !def.id) return;
    def.group = def.group || "classic";
    def.name = def.name || def.id;
    def.desc = def.desc || "";
    def.swatchClass = def.swatchClass || "";
    def.swatchStyle = def.swatchStyle || "";
    def.badge = def.badge || "";
    def.featured = !!def.featured;
    def.variants = Array.isArray(def.variants) ? def.variants : [];

    if (_map[def.id]) {
      _map[def.id] = def;
      for (var i = 0; i < _themes.length; i++) {
        if (_themes[i].id === def.id) {
          _themes[i] = def;
          break;
        }
      }
      return;
    }
    _map[def.id] = def;
    _themes.push(def);
  }

  /* 6 chủ đề cơ bản (Trang 1 trong Kho Chủ Đề) */
  register({
    id: "firefly",
    name: "Đêm Đom Đóm",
    desc: "Trăng, sao băng & đom đóm",
    group: "classic",
    swatchClass: "swatch-firefly"
  });
  register({
    id: "sunset",
    name: "Bến Hoàng Hôn",
    desc: "Chạng vạng tím & đèn trời",
    group: "classic",
    swatchClass: "swatch-sunset"
  });
  register({
    id: "pearl",
    name: "Thủy Cung Ngọc Trai",
    desc: "Sứa biển, san hô & ngọc trai",
    group: "classic",
    swatchClass: "swatch-pearl"
  });
  register({
    id: "sakura_night",
    name: "Đêm Anh Đào",
    desc: "Cành đào đêm, trăng & hoa rơi",
    group: "classic",
    swatchClass: "swatch-sakura-night"
  });
  register({
    id: "moon_smoke",
    name: "Ánh Trăng Hoa Khói",
    desc: "Trăng bạc, sương tím & hoa khói",
    group: "classic",
    swatchClass: "swatch-moon-smoke"
  });
  register({
    id: "lavender_mist",
    name: "Sương Hồng Oải Hương",
    desc: "Cực quang hồng tím & bong bóng",
    group: "classic",
    swatchClass: "swatch-lavender-mist"
  });

  /* Chủ đề mở rộng (Trang 2 trở đi trong Kho Chủ Đề) */
  register({
    id: "zodiac_cancer",
    name: "Nguyệt Triều Cự Giải",
    desc: "Trăng tròn, chòm sao Cự Giải & bong bóng xà cừ",
    group: "zodiac",
    badge: "Cung ♋",
    featured: true,
    swatchClass: "swatch-zodiac-cancer"
  });
  /* Bộ Chủ Đề Nguyên Tố (Đợt 1: Hỏa, Lôi, Thủy) */
  register({
    id: "element_pyro",
    name: "Hỏa Diễm Trại Đêm",
    desc: "Núi lửa mờ sương, phun tàn lửa & sương ấm",
    group: "element",
    badge: "Hỏa",
    featured: true,
    swatchClass: "swatch-element-pyro"
  });
  register({
    id: "element_electro",
    name: "Lôi Vân Đêm Sấm",
    desc: "Torii, anh đào thần, thuyền đắm & sét xa",
    group: "element",
    badge: "Lôi",
    swatchClass: "swatch-element-electro"
  });
  register({
    id: "element_hydro",
    name: "Thủy Triều Lam Ngọc",
    desc: "Biển sâu Fontaine, đàn cá, cá đuối & sứa",
    group: "element",
    badge: "Thủy",
    swatchClass: "swatch-element-hydro"
  });
  register({
    id: "element_geo",
    name: "Tuyệt Vân Gián",
    desc: "Vách đá karst, đình cổ đèn lồng & biển mây kim sa",
    group: "element",
    badge: "Nham",
    swatchClass: "swatch-element-geo"
  });
  register({
    id: "element_dendro",
    name: "Thảo Lâm Sumeru",
    desc: "3 phong cách: Vanarana, Rừng Nấm & Mưa Sương Ngọc",
    group: "element",
    badge: "Thảo · 3",
    featured: true,
    swatchClass: "swatch-element-dendro",
    variants: [
      { id: "vanarana",  name: "Vanarana",       swatch: "linear-gradient(135deg,#1e3832,#4d9a72,#aaf28c)" },
      { id: "mawtiyima", name: "Rừng Nấm",       swatch: "linear-gradient(135deg,#1c363e,#449686,#92f7cd)" },
      { id: "jade_rain", name: "Mưa Sương Ngọc", swatch: "linear-gradient(135deg,#1a373b,#4aa39a,#9ef7df)" }
    ]
  });
  global.ThemeRegistry = {
    GROUPS: GROUPS,
    register: register,

    get: function (id) {
      return _map[id] || null;
    },

    getAll: function () {
      return _themes.slice();
    },

    getValidIds: function () {
      return _themes.map(function (t) { return t.id; });
    },

    getByGroup: function (groupId) {
      if (!groupId || groupId === "all") return _themes.slice();
      return _themes.filter(function (t) { return t.group === groupId; });
    },
    getVariants: function (id) {
      var t = _map[id];
      return t && Array.isArray(t.variants) ? t.variants.slice() : [];
    },

    hasMultipleVariants: function (id) {
      var t = _map[id];
      return !!(t && Array.isArray(t.variants) && t.variants.length >= 2);
    },

    getDefaultVariant: function (id) {
      var t = _map[id];
      return t && Array.isArray(t.variants) && t.variants.length > 0 ? t.variants[0].id : "";
    },

    /* Luôn trả về tối đa 7 mẫu hiển thị ngoài #theme-panel:
       Slot 1 (span-2): chủ đề mở rộng đang dùng (hoặc mẫu featured mới nhất)
       Slot 2..7: 6 chủ đề cơ bản */
    getQuickSeven: function (activeId) {
      var active = _map[activeId] || null;
      var classics = _themes.filter(function (t) { return t.group === "classic"; });
      var extras = _themes.filter(function (t) { return t.group !== "classic"; });

      var topItem = null;
      if (active && active.group !== "classic") {
        topItem = active;
      } else {
        for (var i = extras.length - 1; i >= 0; i--) {
          if (extras[i].featured) {
            topItem = extras[i];
            break;
          }
        }
        if (!topItem && extras.length > 0) topItem = extras[0];
      }

      var result = [];
      if (topItem) {
        result.push({ theme: topItem, span2: true, isActiveExtra: !!(active && active.id === topItem.id) });
      }
      for (var c = 0; c < classics.length && result.length < 7; c++) {
        result.push({ theme: classics[c], span2: false, isActiveExtra: false });
      }
      return result;
    }
  };
})(window);