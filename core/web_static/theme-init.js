/* 首屏同步初始化左栏双模式（float/dock）与禁动画标记，杜绝多页切换时左栏先隐藏再滑出的闪烁 */
(function () {
  "use strict";
  try {
    var d = document.documentElement;
    var ds = d.dataset;
    var ls = localStorage;
    ds.sbBoot = "1";
    var mode = ls.getItem("scdfe_d_sidebar_mode") === "dock" ? "dock" : "float";
    var hidden = mode === "dock" && ls.getItem("scdfe_d_sidebar_hidden") === "1";
    ds.sidebarMode = mode;
    ds.sidebarHidden = hidden ? "1" : "0";
  } catch (_) {}
})();
