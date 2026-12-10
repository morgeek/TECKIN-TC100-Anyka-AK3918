  // Live View client-side digital zoom (ePTZ) + drag-to-pan + 3 saved presets in localStorage (0 camera CPU)
  function initLiveEptz() {
    var wrap = document.querySelector("#view_live .liveview-wrap");
    var img = byId("liveview");
    var vid = byId("liveview_video");
    var panel = byId("eptz_controls");
    if (!wrap || !panel) return;

    var STORAGE_KEY = "tc100.eptz.presets.v1";
    var scale = 1, tx = 0, ty = 0; // tx, ty in percent of element size
    var dragging = false, sx = 0, sy = 0, stx = 0, sty = 0;

    function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }

    function maxShift(z) { return z <= 1 ? 0 : ((z - 1) / (2 * z)) * 100; }

    function apply() {
      var lim = maxShift(scale);
      tx = clamp(tx, -lim, lim);
      ty = clamp(ty, -lim, lim);
      var tf = scale <= 1 ? "" : "scale(" + scale.toFixed(2) + ") translate(" + tx.toFixed(2) + "%, " + ty.toFixed(2) + "%)";
      if (img) { img.style.transform = tf; img.style.transformOrigin = "center center"; }
      if (vid) { vid.style.transform = tf; vid.style.transformOrigin = "center center"; }
      wrap.style.overflow = "hidden";
      wrap.style.cursor = scale > 1 ? (dragging ? "grabbing" : "grab") : "";
      panel.querySelectorAll("[data-eptz-zoom]").forEach(function (btn) {
        var z = parseFloat(btn.getAttribute("data-eptz-zoom"));
        btn.setAttribute("aria-pressed", Math.abs(scale - z) < 0.05 ? "true" : "false");
        btn.classList.toggle("is-link", Math.abs(scale - z) < 0.05);
      });
    }

    function setZoom(z) {
      scale = clamp(z, 1, 4);
      if (scale <= 1) { tx = 0; ty = 0; }
      apply();
    }

    function loadPresets() {
      try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}") || {}; } catch (e) { return {}; }
    }

    function savePresets(p) {
      try { localStorage.setItem(STORAGE_KEY, JSON.stringify(p)); } catch (e) {}
    }

    function refreshPresets() {
      var p = loadPresets();
      panel.querySelectorAll("[data-eptz-preset]").forEach(function (btn) {
        var k = btn.getAttribute("data-eptz-preset");
        btn.classList.toggle("is-info", !!p[k]);
      });
    }

    panel.querySelectorAll("[data-eptz-zoom]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        setZoom(parseFloat(btn.getAttribute("data-eptz-zoom")) || 1);
      });
    });

    var saveMode = false;
    var saveBtn = byId("eptz_save_btn");
    if (saveBtn) {
      saveBtn.addEventListener("click", function () {
        saveMode = !saveMode;
        saveBtn.setAttribute("aria-pressed", saveMode ? "true" : "false");
        saveBtn.classList.toggle("is-warning", saveMode);
      });
    }

    panel.querySelectorAll("[data-eptz-preset]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var k = btn.getAttribute("data-eptz-preset");
        var p = loadPresets();
        if (saveMode) {
          p[k] = { s: scale, x: tx, y: ty };
          savePresets(p);
          saveMode = false;
          if (saveBtn) { saveBtn.setAttribute("aria-pressed", "false"); saveBtn.classList.remove("is-warning"); }
          refreshPresets();
        } else if (p[k]) {
          scale = clamp(Number(p[k].s) || 1, 1, 4);
          tx = Number(p[k].x) || 0;
          ty = Number(p[k].y) || 0;
          apply();
        }
      });
    });

    wrap.addEventListener("dblclick", function () { setZoom(1); });

    wrap.addEventListener("wheel", function (ev) {
      if (!ev.ctrlKey && scale <= 1 && ev.deltaY > 0) return;
      ev.preventDefault();
      setZoom(scale + (ev.deltaY < 0 ? 0.25 : -0.25));
    }, { passive: false });

    function startDrag(cx, cy) {
      if (scale <= 1) return;
      dragging = true; sx = cx; sy = cy; stx = tx; sty = ty;
      apply();
    }
    function moveDrag(cx, cy) {
      if (!dragging) return;
      var rect = wrap.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      tx = stx + ((cx - sx) / rect.width) * (100 / scale);
      ty = sty + ((cy - sy) / rect.height) * (100 / scale);
      apply();
    }
    function endDrag() {
      if (!dragging) return;
      dragging = false;
      apply();
    }

    wrap.addEventListener("mousedown", function (ev) { if (ev.button === 0) { startDrag(ev.clientX, ev.clientY); } });
    window.addEventListener("mousemove", function (ev) { moveDrag(ev.clientX, ev.clientY); });
    window.addEventListener("mouseup", endDrag);
    wrap.addEventListener("touchstart", function (ev) {
      if (ev.touches.length === 1 && scale > 1) startDrag(ev.touches[0].clientX, ev.touches[0].clientY);
    }, { passive: true });
    wrap.addEventListener("touchmove", function (ev) {
      if (dragging && ev.touches.length === 1) { ev.preventDefault(); moveDrag(ev.touches[0].clientX, ev.touches[0].clientY); }
    }, { passive: false });
    wrap.addEventListener("touchend", endDrag);

    refreshPresets();
    apply();

    var shareBtn = byId("live_share_snap");
    if (shareBtn) {
      shareBtn.addEventListener("click", function () {
        var translate = window.tc100T || function (s) { return s; };
        var st = byId("cam_status");
        shareBtn.disabled = true;
        csrfFetch("cgi-bin/action.cgi?cmd=share_snap&format=json", { method: "POST" })
          .then(function (r) { return r.json(); })
          .then(function (d) {
            if (!d || !d.ok || !d.url) throw new Error("share_snap");
            var full = window.location.origin + d.url;
            if (navigator.clipboard && navigator.clipboard.writeText) {
              navigator.clipboard.writeText(full).catch(function () {});
            }
            if (st) st.textContent = translate("Temporary link copied (10 min).") + " " + full;
          })
          .catch(function () { if (st) st.textContent = translate("Could not create link."); })
          .finally(function () { shareBtn.disabled = false; });
      });
    }
  }
