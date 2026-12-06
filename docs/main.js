(function () {
  "use strict";
  document.documentElement.classList.add("js");
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var I18N = window.SITE_I18N || {}, toast = document.getElementById("toast"), toastTimer = null;

  function showToast(msg) {
    if (!toast) return;
    toast.textContent = msg; toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () { toast.classList.remove("is-visible"); }, 1800);
  }

  function legacyCopy(text) {
    var prev = document.activeElement, ta = document.createElement("textarea"), ok = false;
    ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.top = "0"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, ta.value.length);
    try { ok = Boolean(document.execCommand("copy")); } catch (e) { ok = false; }
    document.body.removeChild(ta);
    if (prev && typeof prev.focus === "function") { try { prev.focus(); } catch (e2) {} }
    return ok;
  }

  function copyText(text) {
    return (navigator.clipboard && window.isSecureContext)
      ? navigator.clipboard.writeText(text).then(function () { return true; }, function () { return legacyCopy(text); })
      : Promise.resolve(legacyCopy(text));
  }

  Array.prototype.forEach.call(document.querySelectorAll("[data-copy]"), function (btn) {
    btn.addEventListener("click", function () {
      var sel = btn.getAttribute("data-copy"), target = null;
      if (!sel) return;
      try { target = document.querySelector(sel); } catch (e) { target = null; }
      if (!target) return;
      copyText(target.textContent || "").then(function (ok) {
        window.clearTimeout(btn._copyTimer);
        btn.classList.toggle("is-copied", ok);
        showToast(ok ? (I18N.copied || "已复制到剪贴板") : (I18N.copyFail || "复制失败，请手动选择文本"));
        if (ok) btn._copyTimer = window.setTimeout(function () { btn.classList.remove("is-copied"); }, 1600);
      });
    });
  });

  function bindArrowNav(root, tabs, onSelect) {
    root.addEventListener("keydown", function (ev) {
      var i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      var k = ev.key, next = (k === "ArrowRight" || k === "ArrowDown") ? (i + 1) % tabs.length : (k === "ArrowLeft" || k === "ArrowUp") ? (i - 1 + tabs.length) % tabs.length : k === "Home" ? 0 : k === "End" ? tabs.length - 1 : null;
      if (next !== null) { ev.preventDefault(); onSelect(next); }
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll(".seg"), function (tablist) {
    var tabs = Array.prototype.slice.call(tablist.querySelectorAll('[role="tab"]'));
    if (!tabs.length) return;
    function activate(idx, moveFocus) {
      tabs.forEach(function (t, k) {
        var on = k === idx, ctrl = t.getAttribute("aria-controls"), panel = ctrl ? document.getElementById(ctrl) : null;
        t.setAttribute("aria-selected", on ? "true" : "false"); t.classList.toggle("is-active", on); t.tabIndex = on ? 0 : -1;
        if (panel) { panel.hidden = !on; panel.classList.toggle("is-active", on); }
      });
      if (moveFocus) tabs[idx].focus();
    }
    tabs.forEach(function (t, i) { t.addEventListener("click", function () { activate(i, false); }); });
    bindArrowNav(tablist, tabs, function (idx) { activate(idx, true); });
  });

  function buildWavePath(seed, w, h) {
    var parsed = Number(seed), s = Number.isFinite(parsed) ? ((parsed + 1) >>> 0) || 1 : 1;
    function rnd() { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }
    var cx = h / 2, n = Math.max(1, Math.floor(w / 3)), pts = [], prev = 0.25, i, k;
    for (i = 0; i <= n; i++) {
      prev = prev * 0.52 + (0.3 + 0.7 * Math.sin(Math.PI * Math.min(1, Math.max(0.001, i / n)))) * (0.3 + 0.7 * rnd()) * 0.48;
      pts.push(prev);
    }
    var xAt = function (j) { return j * w / n; }, yT = function (j) { return cx - pts[j] * h * 0.42; }, yB = function (j) { return cx + pts[j] * h * 0.42; };
    var d = "M0," + yT(0).toFixed(1);
    for (k = 1; k <= n; k++) d += " Q" + xAt(k - 1).toFixed(1) + "," + yT(k - 1).toFixed(1) + " " + ((xAt(k - 1) + xAt(k)) / 2).toFixed(1) + "," + ((yT(k - 1) + yT(k)) / 2).toFixed(1);
    d += " L" + w + "," + yT(n).toFixed(1) + " L" + w + "," + yB(n).toFixed(1);
    for (k = n - 1; k >= 0; k--) d += " Q" + xAt(k + 1).toFixed(1) + "," + yB(k + 1).toFixed(1) + " " + ((xAt(k + 1) + xAt(k)) / 2).toFixed(1) + "," + ((yB(k + 1) + yB(k)) / 2).toFixed(1);
    return d + " L0," + yB(0).toFixed(1) + " Z";
  }

  function buildSinePath(w, h) {
    var cx = h / 2, amp = h * 0.34, d = "M0," + cx, x;
    for (x = 2; x <= w; x += 2) d += " L" + x + "," + (cx - amp * Math.sin((x / w) * Math.PI * 14)).toFixed(1);
    return d;
  }

  Array.prototype.forEach.call(document.querySelectorAll(".daw-wave"), function (svg) {
    var seed = svg.getAttribute("data-seed"), path = svg.querySelector("path") || svg.appendChild(document.createElementNS("http:\x2f\x2fwww.w3.org/2000/svg", "path"));
    path.setAttribute("d", seed === "sine" ? buildSinePath(120, 24) : buildWavePath(parseInt(seed, 10), 120, 24));
  });

  var flow = document.getElementById("flow");
  if (flow) {
    var fTabs = Array.prototype.slice.call(flow.querySelectorAll(".flow-tab")), fRoot = flow.querySelector(".flow-tabs");
    var fTexts = Array.prototype.slice.call(flow.querySelectorAll(".flow-text")), fCodes = Array.prototype.slice.call(flow.querySelectorAll(".flow-code")), fLists = Array.prototype.slice.call(flow.querySelectorAll(".verify-list"));
    var fBody = document.getElementById("flow-body"), fDaw = document.getElementById("flow-daw"), fState = document.getElementById("flow-daw-state"), fLbl2 = document.getElementById("flow-label2"), fTitle = document.getElementById("flow-verify-title"), fNote = flow.querySelector('[data-vn="1"]');
    var S_ST = I18N.stepState || ["草稿 · 待执行", "隔离实例 · 运行中", "已验证"], S_LB = I18N.stepLabel2 || ["Track 2", "Track 2", "tone 440Hz"], S_VF = I18N.stepVerify || ["Rea-Cli 预检查 · 离线", "PROOF.JSON · 执行证明", "工程与音频验证"];
    var glowTimer = null, glowEl = null;
    function swap(els, i) {
      els.forEach(function (el, k) {
        el.hidden = k !== i; el.classList.remove("is-active", "is-on");
        if (k === i) { void el.offsetWidth; el.classList.add(el.classList.contains("verify-list") ? "is-on" : "is-active"); }
      });
    }
    function setStep(i, moveFocus) {
      if ((parseInt(flow.getAttribute("data-step"), 10) || 0) === i) return;
      flow.setAttribute("data-step", String(i));
      fTabs.forEach(function (t, k) { t.setAttribute("aria-selected", k === i ? "true" : "false"); t.classList.toggle("is-active", k === i); t.tabIndex = k === i ? 0 : -1; });
      if (fBody) fBody.setAttribute("aria-labelledby", "tab-w" + i);
      swap(fTexts, i); swap(fCodes, i); swap(fLists, i);
      if (fState) { fState.textContent = S_ST[i]; fState.classList.toggle("daw-state-ok", i === 2); }
      if (fLbl2) { fLbl2.textContent = S_LB[i]; fLbl2.classList.toggle("daw-label-dim", i < 2); }
      if (fTitle) fTitle.textContent = S_VF[i];
      if (fNote) fNote.hidden = i !== 1;
      if (!reduceMotion) {
        window.clearTimeout(glowTimer);
        if (glowEl) glowEl.classList.remove("is-glow");
        glowEl = [fCodes[i], fDaw, flow.querySelector(".verify")][i];
        if (glowEl) { glowEl.classList.remove("is-glow"); void glowEl.offsetWidth; glowEl.classList.add("is-glow"); glowTimer = window.setTimeout(function () { if (glowEl) { glowEl.classList.remove("is-glow"); glowEl = null; } }, 560); }
      }
      if (moveFocus && fTabs[i]) fTabs[i].focus();
    }
    fTabs.forEach(function (t, i) { t.addEventListener("click", function () { setStep(i, false); }); });
    if (fRoot && fTabs.length) bindArrowNav(fRoot, fTabs, function (idx) { setStep(idx, true); });
  }

  var bench = document.querySelector(".bench");
  if (bench) {
    var nodes = Array.prototype.slice.call(bench.querySelectorAll(".bench-node")), panels = Array.prototype.slice.call(bench.querySelectorAll(".bench-panel"));
    var setStage = function (i) {
      if (bench.getAttribute("data-stage") === String(i)) return;
      bench.setAttribute("data-stage", String(i));
      nodes.forEach(function (n, k) { n.classList.toggle("is-active", k === i); n.setAttribute("aria-pressed", k === i ? "true" : "false"); });
      panels.forEach(function (p, k) { p.classList.toggle("is-focus", k === i); });
    };
    nodes.forEach(function (n, i) {
      n.addEventListener("pointerenter", function (ev) { if (ev.pointerType === "mouse" || ev.pointerType === "pen") setStage(i); });
      n.addEventListener("click", function () { setStage(i); });
      n.addEventListener("focus", function () { setStage(i); });
    });
  }

  var toggle = document.querySelector(".nav-toggle"), menu = document.getElementById("mobile-menu");
  if (toggle && menu) {
    var setMenu = function (open) {
      menu.hidden = !open; toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? (I18N.menuClose || "关闭菜单") : (I18N.menuOpen || "打开菜单")); toggle.classList.toggle("is-open", open);
    };
    toggle.addEventListener("click", function () { setMenu(menu.hidden); });
    menu.addEventListener("click", function (ev) { if (ev.target && ev.target.closest && ev.target.closest("a")) setMenu(false); });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape" && !menu.hidden) { setMenu(false); toggle.focus(); } });
    window.addEventListener("resize", function () { if (window.matchMedia("(min-width: 761px)").matches && !menu.hidden) setMenu(false); });
  }

  var header = document.getElementById("site-header");
  if (header) {
    var onScroll = function () { header.classList.toggle("is-scrolled", window.scrollY > 8); };
    window.addEventListener("scroll", onScroll, { passive: true }); onScroll();
  }

  var revealEls = document.querySelectorAll(".reveal");
  if (reduceMotion || !("IntersectionObserver" in window)) {
    Array.prototype.forEach.call(revealEls, function (el) { el.classList.add("in-view"); });
  } else {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in-view"); io.unobserve(e.target); } });
    }, { threshold: 0.1, rootMargin: "0px 0px -6% 0px" });
    Array.prototype.forEach.call(revealEls, function (el) { io.observe(el); });
  }
})();
