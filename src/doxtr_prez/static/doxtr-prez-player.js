/* ==========================================================================
   doxtr-prez-player.js: Multi-deck Reveal.js v5 controller, fullscreen UX,
   iPad/Safari touch & fullscreen compatibility, ?prez= / #prez: deep-linking,
   and slide media/effect lifecycle.
   Also exports pure helpers for Node.js unit tests.
   ========================================================================== */
(function (root, factory) {
  var exportsObj = factory(root);
  if (typeof module === "object" && module.exports) {
    module.exports = exportsObj;
  }
  root.DoxtrPrezPlayer = exportsObj;
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  var G = root || (typeof window !== "undefined" ? window : globalThis);

  var BASE_TRANSITIONS = {
    none: true,
    fade: true,
    slide: true,
    convex: true,
    concave: true,
    zoom: true,
    flip: true,
    blur: true,
  };

  function focusNoScroll(el) {
    if (!el || typeof el.focus !== "function") return;
    try {
      el.focus({ preventScroll: true });
    } catch (_err) {
      try {
        el.focus();
      } catch (_err2) {
        /* ignore */
      }
    }
  }

  function getFullscreenElement() {
    if (typeof document === "undefined") return null;
    return document.fullscreenElement || document.webkitFullscreenElement || null;
  }

  function requestElFullscreen(el) {
    if (!el) return;
    var fn = el.requestFullscreen || el.webkitRequestFullscreen;
    if (typeof fn !== "function") return;
    try {
      var res = fn.call(el);
      if (res && typeof res.catch === "function") {
        res.catch(function () {
          /* Cinema full-viewport overlay remains active cleanly. */
        });
      }
    } catch (_err) {
      /* Fallback to cinema overlay. */
    }
  }

  function exitDocFullscreen() {
    if (typeof document === "undefined") return;
    var fn = document.exitFullscreen || document.webkitExitFullscreen;
    if (typeof fn !== "function") return;
    try {
      var res = fn.call(document);
      if (res && typeof res.catch === "function") {
        res.catch(function () {
          /* ignore */
        });
      }
    } catch (_err) {
      /* ignore */
    }
  }

  function parseSlideRef(raw) {
    if (raw === null || raw === undefined) return { h: 0, v: 0 };
    var cleaned = String(raw).trim();
    if (!cleaned) return { h: 0, v: 0 };
    var parts = cleaned.split(".");
    var h = parseInt(parts[0], 10);
    var v = parts.length > 1 ? parseInt(parts[1], 10) : 0;
    return {
      h: Number.isFinite(h) && h >= 0 ? h : 0,
      v: Number.isFinite(v) && v >= 0 ? v : 0,
    };
  }

  function parsePrezDeepLink(search, hash) {
    var searchStr = String(search || "");
    var hashStr = String(hash || "");

    if (searchStr) {
      var params = new URLSearchParams(
        searchStr.charAt(0) === "?" ? searchStr.slice(1) : searchStr
      );
      var prezParam = params.get("prez");
      if (prezParam && prezParam.trim()) {
        var slideFromQuery = parseSlideRef(params.get("slide"));
        return {
          deckId: prezParam.trim(),
          h: slideFromQuery.h,
          v: slideFromQuery.v,
          source: "query",
        };
      }
    }

    if (hashStr.indexOf("#prez:") === 0) {
      var payload = hashStr.slice(6).trim();
      if (payload) {
        var slashIdx = payload.indexOf("/");
        var deckId = slashIdx === -1 ? payload : payload.slice(0, slashIdx);
        var slidePart = slashIdx === -1 ? "" : payload.slice(slashIdx + 1);
        var parsedSlide = parseSlideRef(slidePart);
        if (deckId.trim()) {
          return {
            deckId: deckId.trim(),
            h: parsedSlide.h,
            v: parsedSlide.v,
            source: "hash",
          };
        }
      }
    }
    return null;
  }

  function buildDeepLinkUrl(href, deckId, h, v) {
    var url = new URL(String(href || "http://localhost/"));
    url.searchParams.set("prez", deckId);
    if (typeof h === "number" && (h > 0 || (typeof v === "number" && v > 0))) {
      url.searchParams.set("slide", v && v > 0 ? h + "." + v : String(h));
    } else {
      url.searchParams.delete("slide");
    }
    url.hash = "";
    return url.toString();
  }

  function resolveTransitionCascade(globalVal, deckVal, slideVal) {
    var order = [slideVal, deckVal, globalVal];
    for (var i = 0; i < order.length; i += 1) {
      var candidate = order[i];
      if (candidate !== null && candidate !== undefined && String(candidate).trim() !== "") {
        var norm = String(candidate).trim().toLowerCase().replace(/\s+/g, " ");
        if (BASE_TRANSITIONS[norm]) return norm;
        var parts = norm.split(" ");
        if (parts.length === 2) return norm;
      }
    }
    return "slide";
  }

  function resolveDimensions(shell) {
    var rawAspect = "";
    try {
      rawAspect = shell.style.getPropertyValue("--prez-aspect") || "";
    } catch (_err) {
      rawAspect = "";
    }
    var compact = rawAspect.replace(/\s+/g, "");
    if (compact === "16/10") return { width: 1280, height: 800 };
    if (compact === "4/3") return { width: 1024, height: 768 };
    return { width: 1280, height: 720 };
  }

  function showToast(shell, msg) {
    var toast = shell.querySelector(".doxtr-prez-cinema-toast");
    if (!toast) return;
    toast.textContent = msg;
    toast.classList.add("is-visible");
    G.clearTimeout(shell._prezToastTimer);
    shell._prezToastTimer = G.setTimeout(function () {
      toast.classList.remove("is-visible");
    }, 2600);
  }

  function enterFullscreen(shell, deck, opts) {
    opts = opts || {};
    shell._prezEnteredNativeFs = false;
    shell.classList.add("is-cinema");
    document.documentElement.classList.add("doxtr-prez-scroll-lock");
    document.body.classList.add("doxtr-prez-scroll-lock");

    var fsBtn = shell.querySelector("[data-prez-action='fullscreen']");
    if (fsBtn) {
      fsBtn.setAttribute("aria-pressed", "true");
      fsBtn.textContent = "Exit Fullscreen";
    }

    if (opts.requestNative) {
      requestElFullscreen(shell);
    } else if (opts.fromDeepLink) {
      showToast(shell, "Fullscreen mode · Press F for OS fullscreen · Esc to exit");
    }

    var raf = typeof G.requestAnimationFrame === "function" ? G.requestAnimationFrame : function (cb) { return G.setTimeout(cb, 0); };
    raf(function () {
      if (deck && typeof deck.layout === "function") deck.layout();
      focusNoScroll(shell);
    });
  }

  function exitFullscreen(shell, deck) {
    shell._prezEnteredNativeFs = false;
    shell.classList.remove("is-cinema");
    document.documentElement.classList.remove("doxtr-prez-scroll-lock");
    document.body.classList.remove("doxtr-prez-scroll-lock");

    var fsBtn = shell.querySelector("[data-prez-action='fullscreen']");
    if (fsBtn) {
      fsBtn.setAttribute("aria-pressed", "false");
      fsBtn.textContent = "Fullscreen";
    }

    if (getFullscreenElement() === shell) {
      exitDocFullscreen();
    }

    try {
      var u = new URL(G.location.href);
      var changed = false;
      if (u.searchParams.has("prez") || u.searchParams.has("slide")) {
        u.searchParams.delete("prez");
        u.searchParams.delete("slide");
        changed = true;
      }
      if (u.hash && u.hash.indexOf("#prez:") === 0) {
        u.hash = "";
        changed = true;
      }
      if (changed && G.history && typeof G.history.replaceState === "function") {
        G.history.replaceState(null, "", u.toString());
      }
    } catch (_err) {
      /* ignore */
    }

    var raf = typeof G.requestAnimationFrame === "function" ? G.requestAnimationFrame : function (cb) { return G.setTimeout(cb, 0); };
    raf(function () {
      if (deck && typeof deck.layout === "function") deck.layout();
    });
  }

  function isFullscreenActive(shell) {
    return shell.classList.contains("is-cinema") || getFullscreenElement() === shell;
  }

  function syncMediaOnSlide(slideEl, active) {
    if (!slideEl) return;
    var mediaEls = slideEl.querySelectorAll("video, audio");
    for (var i = 0; i < mediaEls.length; i += 1) {
      var el = mediaEls[i];
      var startSec = parseFloat(el.getAttribute("data-start") || "");
      var endSec = parseFloat(el.getAttribute("data-end") || "");
      if (active) {
        if (Number.isFinite(startSec) && !el._prezBounded) {
          if (typeof el.readyState === "number" && el.readyState >= 1) {
            try {
              el.currentTime = startSec;
            } catch (_err) {
              /* ignore invalid range */
            }
          } else if (typeof el.addEventListener === "function") {
            (function (mediaEl, seekTarget) {
              mediaEl.addEventListener(
                "loadedmetadata",
                function () {
                  try {
                    mediaEl.currentTime = seekTarget;
                  } catch (_err2) {
                    /* ignore */
                  }
                },
                { once: true }
              );
            })(el, startSec);
          }
        }
        if (Number.isFinite(endSec) && !el._prezEndWired && typeof el.addEventListener === "function") {
          el._prezEndWired = true;
          (function (limit) {
            el.addEventListener("timeupdate", function () {
              if (this.currentTime >= limit) {
                this.pause();
              }
            });
          })(endSec);
        }
        el._prezBounded = true;
        if (el.hasAttribute("data-autoplay") && typeof el.play === "function") {
          try {
            var p = el.play();
            if (p && typeof p.catch === "function") p.catch(function () {});
          } catch (_err3) {
            /* ignore autoplay blocks */
          }
        }
      } else {
        if (typeof el.pause === "function" && !el.paused) el.pause();
      }
    }

    var ytFrames = slideEl.querySelectorAll("iframe[data-prez-youtube]");
    for (var j = 0; j < ytFrames.length; j += 1) {
      var frame = ytFrames[j];
      if (!active && frame.contentWindow) {
        frame.contentWindow.postMessage(
          JSON.stringify({ event: "command", func: "pauseVideo", args: [] }),
          "*"
        );
      } else if (active && frame.hasAttribute("data-autoplay") && frame.contentWindow) {
        frame.contentWindow.postMessage(
          JSON.stringify({ event: "command", func: "playVideo", args: [] }),
          "*"
        );
      }
    }
  }

  function runTypewriter(container) {
    if (!container) return;
    var els = container.querySelectorAll(".doxtr-prez-fx--typewriter[data-full-text]");
    for (var i = 0; i < els.length; i += 1) {
      (function (el) {
        var full = el.getAttribute("data-full-text") || "";
        el.textContent = "";
        var idx = 0;
        G.clearInterval(el._prezTypeTimer);
        el._prezTypeTimer = G.setInterval(function () {
          idx += 1;
          el.textContent = full.slice(0, idx);
          if (idx >= full.length) {
            G.clearInterval(el._prezTypeTimer);
          }
        }, 28);
      })(els[i]);
    }
  }

  function bindYouTubeFacades(shell) {
    var facades = shell.querySelectorAll("button.doxtr-prez-youtube-facade[data-embed-src]");
    for (var i = 0; i < facades.length; i += 1) {
      facades[i].addEventListener("click", function () {
        var src = this.getAttribute("data-embed-src");
        if (!src || !this.parentElement) return;
        var iframe = document.createElement("iframe");
        iframe.src = src + (src.indexOf("?") === -1 ? "?autoplay=1" : "&autoplay=1");
        iframe.setAttribute("data-prez-youtube", "1");
        iframe.setAttribute("allow", "autoplay; encrypted-media; picture-in-picture");
        iframe.setAttribute("allowfullscreen", "1");
        iframe.title = this.getAttribute("data-title") || "YouTube Video";
        this.parentElement.replaceChild(iframe, this);
      });
    }
  }

  function updateToolbarAndNotes(shell, deck) {
    if (!deck) return;
    var indices = deck.getIndices ? deck.getIndices() : { h: 0, v: 0 };
    var total = deck.getTotalSlides ? deck.getTotalSlides() : 1;
    var currentSlide = deck.getCurrentSlide ? deck.getCurrentSlide() : null;
    var slidePos =
      currentSlide && deck.getSlidePastCount
        ? deck.getSlidePastCount(currentSlide) + 1
        : (indices.h || 0) + 1;

    var counter = shell.querySelector(".doxtr-prez-counter");
    if (counter) {
      counter.textContent = slidePos + " / " + Math.max(total || 1, 1);
    }

    var notesDrawer = shell.querySelector(".doxtr-prez-notes-drawer");
    if (notesDrawer && currentSlide) {
      var notesEl = currentSlide.querySelector("aside.notes");
      notesDrawer.innerHTML = notesEl ? notesEl.innerHTML : "<em>No speaker notes for this slide.</em>";
    }
  }

  function initDeckShell(shell, registries) {
    if (!shell || shell._prezDeck) return null;
    var deckEl = shell.querySelector(".doxtr-prez-deck");
    if (!deckEl || typeof G.Reveal !== "function") return null;

    var deckId = shell.getAttribute("data-prez-id") || "";
    var transition = shell.getAttribute("data-prez-transition") || "slide";
    var speed = shell.getAttribute("data-prez-speed") || "default";
    var bgTransition = shell.getAttribute("data-prez-bg-transition") || "fade";
    var controls = shell.getAttribute("data-prez-controls") !== "false";
    var progress = shell.getAttribute("data-prez-progress") !== "false";
    var slideNumber = shell.getAttribute("data-prez-slide-number") !== "false";
    var dims = resolveDimensions(shell);

    var plugins = [];
    if (typeof G.RevealNotes === "function") {
      plugins.push(G.RevealNotes);
    }

    var deck = new G.Reveal(deckEl, {
      embedded: true,
      keyboardCondition: "focused",
      touch: true,
      hash: false,
      history: false,
      respondToHashChanges: false,
      controls: controls,
      progress: progress,
      slideNumber: slideNumber,
      transition: transition,
      transitionSpeed: speed,
      backgroundTransition: bgTransition,
      center: false,
      margin: 0.04,
      width: dims.width,
      height: dims.height,
      plugins: plugins,
    });

    shell._prezDeck = deck;
    if (deckId) registries[deckId] = { shell: shell, deck: deck };

    bindYouTubeFacades(shell);

    deck.initialize().then(function () {
      if (G.DoxtrPrezZoom && typeof G.DoxtrPrezZoom.attachDeck === "function") {
        G.DoxtrPrezZoom.attachDeck(shell, deck);
      }

      if (shell._prezPendingSlide) {
        deck.slide(shell._prezPendingSlide.h, shell._prezPendingSlide.v);
        shell._prezPendingSlide = null;
      }

      updateToolbarAndNotes(shell, deck);
      if (typeof deck.getCurrentSlide === "function") {
        var activeSlide = deck.getCurrentSlide();
        syncMediaOnSlide(activeSlide, true);
        runTypewriter(activeSlide);
      }
      if (typeof deck.layout === "function") deck.layout();
    });

    deck.on("slidechanged", function (ev) {
      if (ev && ev.previousSlide) syncMediaOnSlide(ev.previousSlide, false);
      if (ev && ev.currentSlide) {
        syncMediaOnSlide(ev.currentSlide, true);
        runTypewriter(ev.currentSlide);
      }
      updateToolbarAndNotes(shell, deck);
    });

    deck.on("fragmentshown", function (ev) {
      if (ev && ev.fragment) runTypewriter(ev.fragment);
    });

    var prevBtn = shell.querySelector("[data-prez-action='prev']");
    var nextBtn = shell.querySelector("[data-prez-action='next']");
    var overviewBtn = shell.querySelector("[data-prez-action='overview']");
    var notesBtn = shell.querySelector("[data-prez-action='notes']");
    var fsBtn = shell.querySelector("[data-prez-action='fullscreen']");
    var linkBtn = shell.querySelector("[data-prez-action='copy-link']");
    var notesDrawer = shell.querySelector(".doxtr-prez-notes-drawer");

    if (prevBtn) {
      prevBtn.addEventListener("click", function () {
        deck.prev();
        focusNoScroll(shell);
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", function () {
        deck.next();
        focusNoScroll(shell);
      });
    }
    if (overviewBtn) {
      overviewBtn.addEventListener("click", function () {
        deck.toggleOverview();
        focusNoScroll(shell);
      });
    }

    if (notesBtn && notesDrawer) {
      notesBtn.addEventListener("click", function () {
        notesDrawer.classList.toggle("is-open");
        notesBtn.setAttribute("aria-expanded", String(notesDrawer.classList.contains("is-open")));
        if (typeof deck.layout === "function") deck.layout();
      });
    }

    if (fsBtn) {
      fsBtn.addEventListener("click", function () {
        if (isFullscreenActive(shell)) {
          exitFullscreen(shell, deck);
        } else {
          enterFullscreen(shell, deck, { requestNative: true });
        }
      });
    }

    if (linkBtn) {
      linkBtn.addEventListener("click", function () {
        var idx = deck.getIndices ? deck.getIndices() : { h: 0, v: 0 };
        var link = buildDeepLinkUrl(G.location.href, deckId, idx.h, idx.v);
        if (G.navigator && G.navigator.clipboard && G.navigator.clipboard.writeText) {
          G.navigator.clipboard.writeText(link).then(
            function () { showToast(shell, "Fullscreen link copied"); },
            function () { showToast(shell, link); }
          );
        } else {
          showToast(shell, link);
        }
      });
    }

    shell.addEventListener("keydown", function (ev) {
      var tag = ev.target && ev.target.tagName ? ev.target.tagName.toLowerCase() : "";
      if (tag === "input" || tag === "textarea") return;

      if (ev.key === "f" || ev.key === "F") {
        ev.preventDefault();
        if (isFullscreenActive(shell)) {
          if (getFullscreenElement() !== shell && (typeof shell.requestFullscreen === "function" || typeof shell.webkitRequestFullscreen === "function")) {
            enterFullscreen(shell, deck, { requestNative: true });
          } else {
            exitFullscreen(shell, deck);
          }
        } else {
          enterFullscreen(shell, deck, { requestNative: true });
        }
        return;
      }

      if (ev.key === "Escape") {
        if (G.DoxtrPrezZoom && typeof G.DoxtrPrezZoom.handleEscape === "function") {
          if (G.DoxtrPrezZoom.handleEscape(deck.getCurrentSlide())) {
            ev.preventDefault();
            return;
          }
        }
        if (deck.isOverview && deck.isOverview()) {
          deck.toggleOverview(false);
          ev.preventDefault();
          return;
        }
        if (notesDrawer && notesDrawer.classList.contains("is-open")) {
          notesDrawer.classList.remove("is-open");
          ev.preventDefault();
          return;
        }
        if (isFullscreenActive(shell)) {
          ev.preventDefault();
          exitFullscreen(shell, deck);
        }
      }
    });

    if (typeof G.ResizeObserver === "function") {
      var ro = new G.ResizeObserver(function () {
        if (typeof deck.layout === "function") deck.layout();
      });
      ro.observe(shell);
    }

    return { shell: shell, deck: deck };
  }

  function applyDeepLink(registries, opts) {
    var loc = G.location || { search: "", hash: "" };
    var deepLink = parsePrezDeepLink(loc.search, loc.hash);
    if (!deepLink || !registries[deepLink.deckId]) return false;

    var entry = registries[deepLink.deckId];
    entry.shell._prezPendingSlide = { h: deepLink.h, v: deepLink.v };
    enterFullscreen(entry.shell, entry.deck, opts || { fromDeepLink: true });
    if (entry.deck.isReady && entry.deck.isReady()) {
      entry.deck.slide(deepLink.h, deepLink.v);
      updateToolbarAndNotes(entry.shell, entry.deck);
      if (typeof entry.deck.layout === "function") entry.deck.layout();
    }
    return true;
  }

  function bootAll() {
    if (typeof document === "undefined") return {};
    var registries = {};
    var shells = document.querySelectorAll(".doxtr-prez-shell[data-prez-id]");
    for (var i = 0; i < shells.length; i += 1) {
      try {
        initDeckShell(shells[i], registries);
      } catch (err) {
        if (typeof console !== "undefined" && console.error) {
          console.error("doxtr-prez init error:", err);
        }
      }
    }

    applyDeepLink(registries, { fromDeepLink: true });

    var inlineLinks = document.querySelectorAll("a.doxtr-prez-link[data-prez-target]");
    for (var j = 0; j < inlineLinks.length; j += 1) {
      inlineLinks[j].addEventListener("click", function (ev) {
        var targetId = this.getAttribute("data-prez-target") || "";
        var entry = registries[targetId];
        if (!entry) return;
        ev.preventDefault();
        var sRef = parseSlideRef(this.getAttribute("data-prez-slide") || "0");
        if (entry.deck && entry.deck.isReady && entry.deck.isReady()) {
          entry.deck.slide(sRef.h, sRef.v);
          updateToolbarAndNotes(entry.shell, entry.deck);
        } else {
          entry.shell._prezPendingSlide = sRef;
        }
        enterFullscreen(entry.shell, entry.deck, { requestNative: true });
      });
    }

    function onFsChange() {
      var activeFs = getFullscreenElement();
      Object.keys(registries).forEach(function (id) {
        var item = registries[id];
        if (!item) return;
        if (activeFs === item.shell) {
          item.shell._prezEnteredNativeFs = true;
        } else if (item.shell._prezEnteredNativeFs && item.shell.classList.contains("is-cinema")) {
          exitFullscreen(item.shell, item.deck);
          return;
        }
        if (item.deck && typeof item.deck.layout === "function") {
          item.deck.layout();
        }
      });
    }

    document.addEventListener("fullscreenchange", onFsChange);
    document.addEventListener("webkitfullscreenchange", onFsChange);

    if (typeof G.addEventListener === "function") {
      G.addEventListener("hashchange", function () {
        applyDeepLink(registries, { fromDeepLink: true });
      });
      G.addEventListener("doxtr:layoutchange", function () {
        Object.keys(registries).forEach(function (id) {
          var item = registries[id];
          if (item && item.deck && typeof item.deck.layout === "function") item.deck.layout();
        });
      });
    }

    return registries;
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", bootAll);
    } else {
      bootAll();
    }
  }

  return {
    parseSlideRef: parseSlideRef,
    parsePrezDeepLink: parsePrezDeepLink,
    buildDeepLinkUrl: buildDeepLinkUrl,
    resolveTransitionCascade: resolveTransitionCascade,
    bootAll: bootAll,
  };
});
