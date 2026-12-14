/* ==========================================================================
   doxtr-prez-zoom.js: Interactive D2 multi-layer drill-down, multi-format
   focus pan/zoom camera, fragment zoom tours, and cross-slide zoom.
   Exports pure math/encoding helpers for Node.js unit tests.
   ========================================================================== */
(function (root, factory) {
  var exportsObj = factory(root);
  if (typeof module === "object" && module.exports) {
    module.exports = exportsObj;
  }
  root.DoxtrPrezZoom = exportsObj;
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  var G = root || (typeof window !== "undefined" ? window : globalThis);

  function escapeCssIdent(val) {
    if (G.CSS && typeof G.CSS.escape === "function") {
      return G.CSS.escape(val);
    }
    return String(val).replace(/([^\w-])/g, "\\$1");
  }

  function encodeD2ShapeClass(shapeId) {
    var text = String(shapeId || "").trim();
    if (!text) return "";
    if (typeof Buffer === "function") {
      return Buffer.from(text, "utf8").toString("base64");
    }
    if (typeof btoa === "function" && typeof TextEncoder === "function") {
      var bytes = new TextEncoder().encode(text);
      var bin = "";
      for (var i = 0; i < bytes.length; i += 1) {
        bin += String.fromCharCode(bytes[i]);
      }
      return btoa(bin);
    }
    return "";
  }

  function parsePercentRect(spec) {
    var raw = String(spec || "").trim();
    if (!raw || raw.indexOf(",") === -1) return null;
    var parts = raw.split(",");
    if (parts.length !== 4) return null;
    var vals = [];
    for (var i = 0; i < 4; i += 1) {
      var num = parseFloat(parts[i].replace("%", "").trim());
      if (!Number.isFinite(num) || num < 0) return null;
      vals.push(num);
    }
    if (vals[2] <= 0 || vals[3] <= 0) return null;
    var maxV = Math.max(vals[0], vals[1], vals[2], vals[3]);
    if (maxV > 1) {
      for (var j = 0; j < 4; j += 1) vals[j] /= 100;
    }
    return { x: vals[0], y: vals[1], w: vals[2], h: vals[3] };
  }

  function computeCameraTransform(stageRect, targetRect, paddingRatio) {
    if (!stageRect || !targetRect || stageRect.width <= 0 || stageRect.height <= 0) {
      return { tx: 0, ty: 0, scale: 1 };
    }
    if (targetRect.width <= 0 || targetRect.height <= 0) {
      return { tx: 0, ty: 0, scale: 1 };
    }
    var pad = typeof paddingRatio === "number" ? paddingRatio : 0.12;
    var availW = stageRect.width * Math.max(0.2, 1 - 2 * pad);
    var availH = stageRect.height * Math.max(0.2, 1 - 2 * pad);
    var rawScale = Math.min(availW / targetRect.width, availH / targetRect.height);
    var scale = Math.max(1, Math.min(8, rawScale));

    var targetCx = (targetRect.left - stageRect.left) + targetRect.width / 2;
    var targetCy = (targetRect.top - stageRect.top) + targetRect.height / 2;
    var tx = stageRect.width / 2 - targetCx * scale;
    var ty = stageRect.height / 2 - targetCy * scale;
    return { tx: tx, ty: ty, scale: scale };
  }

  function pushBreadcrumb(stack, boardId, label) {
    var next = stack ? stack.slice() : [];
    for (var i = 0; i < next.length; i += 1) {
      if (next[i].boardId === boardId) {
        return next.slice(0, i + 1);
      }
    }
    next.push({ boardId: boardId, label: label || boardId });
    return next;
  }

  function popBreadcrumb(stack) {
    if (!stack || stack.length <= 1) return stack ? stack.slice() : [];
    return stack.slice(0, stack.length - 1);
  }

  function findFocusElement(canvas, focus) {
    var target = String(focus || "").trim();
    if (!target || !canvas) return null;

    var pct = parsePercentRect(target);
    if (pct) return { percentRect: pct };

    var cleanId = target.charAt(0) === "#" ? target.slice(1) : target;
    var escId = escapeCssIdent(cleanId);
    var byId = canvas.querySelector("[id='" + escId + "']");
    if (byId) return { element: byId };

    var b64 = encodeD2ShapeClass(cleanId);
    if (b64) {
      var groups = canvas.querySelectorAll("g");
      for (var i = 0; i < groups.length; i += 1) {
        var cls = (groups[i].getAttribute("class") || "").split(/\s+/);
        if (cls.indexOf(b64) !== -1 || cls.indexOf(cleanId) !== -1) {
          return { element: groups[i] };
        }
      }
    }

    var cell = canvas.querySelector("[data-cell-id='" + escId + "']");
    if (cell) return { element: cell };

    var lower = cleanId.toLowerCase();
    var candidates = canvas.querySelectorAll("g");
    for (var j = 0; j < candidates.length; j += 1) {
      var txt = (candidates[j].textContent || "").trim().toLowerCase();
      if (txt && txt.indexOf(lower) !== -1) {
        return { element: candidates[j] };
      }
    }
    return null;
  }

  function applyLayersFilter(canvas, layersSpec) {
    if (!canvas) return;
    var wanted = {};
    var parts = String(layersSpec || "").split(",");
    var count = 0;
    for (var i = 0; i < parts.length; i += 1) {
      var p = parts[i].trim();
      if (p) {
        wanted[p] = true;
        count += 1;
      }
    }
    var svg = canvas.querySelector("svg");
    if (!svg || count === 0) return;
    var groups = svg.children;
    for (var j = 0; j < groups.length; j += 1) {
      var g = groups[j];
      if (g.tagName.toLowerCase() !== "g") continue;
      var gid = g.getAttribute("id") || "";
      var label = g.getAttribute("inkscape:label") || "";
      if (!gid && !label) continue;
      g.style.display = wanted[gid] || wanted[label] ? "" : "none";
    }
  }

  function resetCamera(canvas) {
    if (!canvas) return;
    canvas.style.transform = "translate3d(0px, 0px, 0px) scale(1)";
  }

  function zoomToTarget(stageWrap, canvas, focus, paddingPct) {
    resetCamera(canvas);
    if (!focus) return;
    var match = findFocusElement(canvas, focus);
    if (!match) return;
    var wrapRect = stageWrap.getBoundingClientRect();
    var targetRect = null;
    if (match.percentRect) {
      var content = canvas.querySelector("svg, img") || canvas;
      var cRect = content.getBoundingClientRect();
      targetRect = {
        left: cRect.left + match.percentRect.x * cRect.width,
        top: cRect.top + match.percentRect.y * cRect.height,
        width: match.percentRect.w * cRect.width,
        height: match.percentRect.h * cRect.height,
      };
    } else if (match.element) {
      targetRect = match.element.getBoundingClientRect();
    }
    if (!targetRect) return;
    var padRatio = typeof paddingPct === "number" ? paddingPct / 100 : 0.12;
    var cam = computeCameraTransform(wrapRect, targetRect, padRatio);
    canvas.style.transform =
      "translate3d(" + cam.tx.toFixed(1) + "px, " + cam.ty.toFixed(1) + "px, 0px) scale(" + cam.scale.toFixed(3) + ")";
  }

  function initStage(stage) {
    if (!stage || stage._prezZoomBound) return;
    stage._prezZoomBound = true;

    var manifestEl = stage.querySelector("script.doxtr-prez-diagram-manifest");
    if (!manifestEl) return;
    var manifest = {};
    try {
      manifest = JSON.parse(manifestEl.textContent || "{}");
    } catch (_err) {
      return;
    }

    var boards = manifest.boards || [];
    var boardMap = {};
    for (var i = 0; i < boards.length; i += 1) {
      boardMap[boards[i].boardId] = boards[i];
    }

    var wrap = stage.querySelector(".doxtr-prez-diagram-canvas-wrap");
    var canvas = stage.querySelector(".doxtr-prez-diagram-canvas");
    var hud = stage.querySelector(".doxtr-prez-diagram-hud");
    var captionEl = stage.querySelector(".doxtr-prez-zoom-caption");
    var initialId = manifest.initialBoard || (boards[0] ? boards[0].boardId : "root");
    var state = {
      currentBoardId: initialId,
      breadcrumbs: [{ boardId: initialId, label: (boardMap[initialId] && boardMap[initialId].label) || "Overview" }],
      currentFocus: manifest.initialFocus || "",
    };
    stage._prezZoomState = state;

    function renderHud() {
      if (!hud) return;
      hud.innerHTML = "";
      if (state.breadcrumbs.length > 1) {
        var backBtn = document.createElement("button");
        backBtn.type = "button";
        backBtn.className = "doxtr-prez-crumb-btn";
        backBtn.textContent = "← Back";
        backBtn.addEventListener("click", function () {
          state.breadcrumbs = popBreadcrumb(state.breadcrumbs);
          var prev = state.breadcrumbs[state.breadcrumbs.length - 1];
          activateBoard(prev.boardId, { resetCrumbs: false, focus: "" });
        });
        hud.appendChild(backBtn);
      }

      for (var c = 0; c < state.breadcrumbs.length; c += 1) {
        (function (crumb, isLast) {
          var btn = document.createElement("button");
          btn.type = "button";
          btn.className = "doxtr-prez-crumb-btn" + (isLast ? " is-active" : "");
          btn.textContent = crumb.label;
          btn.addEventListener("click", function () {
            state.breadcrumbs = pushBreadcrumb(state.breadcrumbs, crumb.boardId, crumb.label);
            activateBoard(crumb.boardId, { resetCrumbs: false, focus: "" });
          });
          hud.appendChild(btn);
        })(state.breadcrumbs[c], c === state.breadcrumbs.length - 1);
      }

      var activeBoard = boardMap[state.currentBoardId];
      var extraBoards = boards.filter(function (b) {
        return b.parentId === state.currentBoardId || b.kind === "scenario" || b.kind === "step" || b.kind === "page";
      });
      if (extraBoards.length > 0 && boards.length > 1) {
        for (var e = 0; e < extraBoards.length; e += 1) {
          (function (b) {
            var pill = document.createElement("button");
            pill.type = "button";
            pill.className = "doxtr-prez-board-pill" + (b.boardId === state.currentBoardId ? " is-active" : "");
            pill.textContent = b.label;
            pill.addEventListener("click", function () {
              activateBoard(b.boardId, { focus: "" });
            });
            hud.appendChild(pill);
          })(extraBoards[e]);
        }
      }

      if (state.currentFocus) {
        var resetBtn = document.createElement("button");
        resetBtn.type = "button";
        resetBtn.className = "doxtr-prez-crumb-btn";
        resetBtn.textContent = "Reset Zoom";
        resetBtn.addEventListener("click", function () {
          state.currentFocus = "";
          resetCamera(canvas);
        });
        hud.appendChild(resetBtn);
      }
      hud.style.display = hud.children.length > 0 || boards.length > 1 ? "flex" : "none";
      void activeBoard;
    }

    function activateBoard(boardId, opts) {
      opts = opts || {};
      var b = boardMap[boardId] || boardMap[initialId];
      if (!b) return;
      state.currentBoardId = b.boardId;
      if (opts.resetCrumbs !== false) {
        state.breadcrumbs = pushBreadcrumb(state.breadcrumbs, b.boardId, b.label);
      }

      if (b.svgHtml) {
        canvas.innerHTML = b.svgHtml;
      } else if (b.imgSrc) {
        var isDark =
          document.documentElement.getAttribute("data-color-scheme") === "dark" ||
          (document.body && document.body.classList.contains("doxtr-scheme-dark"));
        var src = isDark && b.darkImgSrc ? b.darkImgSrc : b.imgSrc;
        canvas.innerHTML = '<img src="' + src + '" alt="' + (b.label || "Diagram") + '" />';
      }

      if (opts.layers) {
        applyLayersFilter(canvas, opts.layers);
      }

      state.currentFocus = opts.focus || "";
      renderHud();

      window.requestAnimationFrame(function () {
        if (state.currentFocus) {
          zoomToTarget(wrap, canvas, state.currentFocus, opts.padding);
        } else {
          resetCamera(canvas);
        }
      });
    }

    canvas.addEventListener("click", function (ev) {
      var target = ev.target && ev.target.closest ? ev.target.closest("[data-prez-board], [data-d2-board]") : null;
      if (!target) return;
      ev.preventDefault();
      var nextId = target.getAttribute("data-prez-board") || target.getAttribute("data-d2-board");
      if (!nextId || !boardMap[nextId]) return;
      var targetRect = target.getBoundingClientRect();
      var wrapRect = wrap.getBoundingClientRect();
      var cam = computeCameraTransform(wrapRect, targetRect, 0.12);
      canvas.style.transform =
        "translate3d(" + cam.tx.toFixed(1) + "px, " + cam.ty.toFixed(1) + "px, 0px) scale(" + cam.scale.toFixed(3) + ")";
      window.setTimeout(function () {
        activateBoard(nextId, { focus: "" });
      }, 240);
    });

    stage._prezApplyStep = function (stepObj) {
      if (!stepObj) {
        state.breadcrumbs = [{ boardId: initialId, label: (boardMap[initialId] && boardMap[initialId].label) || "Overview" }];
        activateBoard(initialId, { resetCrumbs: false, focus: manifest.initialFocus || "", padding: manifest.padding, layers: manifest.layers });
        if (captionEl) captionEl.textContent = manifest.baseCaption || "";
        return;
      }
      var targetBoard = stepObj.board || state.currentBoardId || initialId;
      activateBoard(targetBoard, {
        focus: stepObj.focus || "",
        padding: stepObj.padding || manifest.padding,
        layers: stepObj.layers || manifest.layers,
      });
      if (captionEl) captionEl.textContent = stepObj.caption || manifest.baseCaption || "";
    };

    activateBoard(initialId, {
      resetCrumbs: false,
      focus: manifest.initialFocus || "",
      padding: manifest.padding,
      layers: manifest.layers,
    });
  }

  function attachDeck(shell, deck) {
    var stages = shell.querySelectorAll(".doxtr-prez-diagram-stage");
    for (var i = 0; i < stages.length; i += 1) {
      initStage(stages[i]);
    }

    function syncSlideZoomSteps(slideEl) {
      if (!slideEl) return;
      var slideStages = slideEl.querySelectorAll(".doxtr-prez-diagram-stage");
      for (var s = 0; s < slideStages.length; s += 1) {
        var st = slideStages[s];
        var markers = st.querySelectorAll(".doxtr-prez-zoom-marker");
        var activeIdx = -1;
        for (var m = 0; m < markers.length; m += 1) {
          if (markers[m].classList.contains("visible")) {
            activeIdx = m;
          }
        }
        if (typeof st._prezApplyStep === "function") {
          if (activeIdx === -1) {
            st._prezApplyStep(null);
          } else {
            try {
              var payload = JSON.parse(markers[activeIdx].getAttribute("data-prez-step") || "{}");
              st._prezApplyStep(payload);
            } catch (_err) {
              /* ignore */
            }
          }
        }
      }
    }

    deck.on("fragmentshown", function () { syncSlideZoomSteps(deck.getCurrentSlide()); });
    deck.on("fragmenthidden", function () { syncSlideZoomSteps(deck.getCurrentSlide()); });
    deck.on("slidechanged", function (ev) { syncSlideZoomSteps(ev.currentSlide); });
  }

  function handleEscape(slideEl) {
    if (!slideEl) return false;
    var stages = slideEl.querySelectorAll(".doxtr-prez-diagram-stage");
    for (var i = 0; i < stages.length; i += 1) {
      var st = stages[i];
      var state = st._prezZoomState;
      if (state && (state.currentFocus || state.breadcrumbs.length > 1)) {
        if (state.currentFocus) {
          state.currentFocus = "";
          resetCamera(st.querySelector(".doxtr-prez-diagram-canvas"));
          var hud = st.querySelector(".doxtr-prez-diagram-hud");
          if (hud) {
            var resetBtn = hud.querySelector("button:last-child");
            if (resetBtn && resetBtn.textContent === "Reset Zoom") resetBtn.remove();
          }
          return true;
        }
        var backBtn = st.querySelector(".doxtr-prez-diagram-hud .doxtr-prez-crumb-btn");
        if (backBtn && backBtn.textContent.indexOf("Back") !== -1) {
          backBtn.click();
          return true;
        }
      }
    }
    return false;
  }

  return {
    encodeD2ShapeClass: encodeD2ShapeClass,
    parsePercentRect: parsePercentRect,
    computeCameraTransform: computeCameraTransform,
    pushBreadcrumb: pushBreadcrumb,
    popBreadcrumb: popBreadcrumb,
    attachDeck: attachDeck,
    handleEscape: handleEscape,
  };
});
