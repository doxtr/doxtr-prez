/* ==========================================================================
   doxtr-prez-player.js: Multi-deck Reveal.js v5 controller, fullscreen UX,
   ?prez= / #prez: deep-linking, and slide media/effect lifecycle.
   Also exports pure helpers for Node.js unit tests.
   ========================================================================== */
(function (root, factory) {
  var exportsObj = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = exportsObj;
  }
  root.DoxtrPrezPlayer = exportsObj;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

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

  function showToast(shell, msg) {
    var toast = shell.querySelector(".doxtr-prez-cinema-toast");
    if (!toast) return;
    toast.textContent = msg;
    toast.classList.add("is-visible");
    window.clearTimeout(shell._prezToastTimer);
    shell._prezToastTimer = window.setTimeout(function () {
      toast.classList.remove("is-visible");
    }, 2600);
  }

  function enterFullscreen(shell, deck, opts) {
    opts = opts || {};
    shell.classList.add("is-cinema");
    document.documentElement.classList.add("doxtr-prez-scroll-lock");
    document.body.classList.add("doxtr-prez-scroll-lock");

    var fsBtn = shell.querySelector("[data-prez-action='fullscreen']");
    if (fsBtn) {
      fsBtn.setAttribute("aria-pressed", "true");
      fsBtn.textContent = "Exit Fullscreen";
    }

    if (opts.requestNative && typeof shell.requestFullscreen === "function") {
      try {
        var maybePromise = shell.requestFullscreen();
        if (maybePromise && typeof maybePromise.catch === "function") {
          maybePromise.catch(function () {
            /* Cinema full-viewport overlay remains active cleanly. */
          });
        }
      } catch (_err) {
        /* Fallback to cinema overlay. */
      }
    } else if (opts.fromDeepLink) {
      showToast(shell, "Fullscreen mode · Press F for OS fullscreen · Esc to exit");
    }

    window.requestAnimationFrame(function () {
      if (deck && typeof deck.layout === "function") deck.layout();
      shell.focus();
    });
  }

  function exitFullscreen(shell, deck) {
    shell.classList.remove("is-cinema");
    document.documentElement.classList.remove("doxtr-prez-scroll-lock");
    document.body.classList.remove("doxtr-prez-scroll-lock");

    var fsBtn = shell.querySelector("[data-prez-action='fullscreen']");
    if (fsBtn) {
      fsBtn.setAttribute("aria-pressed", "false");
      fsBtn.textContent = "Fullscreen";
    }

    if (document.fullscreenElement === shell && typeof document.exitFullscreen === "function") {
      try {
        document.exitFullscreen();
      } catch (_err) {
        /* ignore */
      }
    }

    try {
      var u = new URL(window.location.href);
      if (u.searchParams.has("prez")) {
        u.searchParams.delete("prez");
        u.searchParams.delete("slide");
        window.history.replaceState(null, "", u.toString());
      }
    } catch (_err) {
      /* ignore */
    }

    window.requestAnimationFrame(function () {
      if (deck && typeof deck.layout === "function") deck.layout();
    });
  }

  function isFullscreenActive(shell) {
    return shell.classList.contains("is-cinema") || document.fullscreenElement === shell;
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
          el.currentTime = startSec;
        }
        if (Number.isFinite(endSec) && !el._prezEndWired) {
          el._prezEndWired = true;
          el.addEventListener("timeupdate", function () {
            if (this.currentTime >= endSec) {
              this.pause();
            }
          });
        }
        el._prezBounded = true;
        if (el.hasAttribute("data-autoplay")) {
          var p = el.play();
          if (p && typeof p.catch === "function") p.catch(function () {});
        }
      } else {
        if (!el.paused) el.pause();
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
        window.clearInterval(el._prezTypeTimer);
        el._prezTypeTimer = window.setInterval(function () {
          idx += 1;
          el.textContent = full.slice(0, idx);
          if (idx >= full.length) {
            window.clearInterval(el._prezTypeTimer);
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
    var indices = deck.getIndices();
    var total = deck.getTotalSlides();
    var currentSlide = deck.getCurrentSlide();
    var slidePos = deck.getSlidePastCount ? deck.getSlidePastCount(currentSlide) + 1 : indices.h + 1;

    var counter = shell.querySelector(".doxtr-prez-counter");
    if (counter) {
      counter.textContent = slidePos + " / " + total;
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
    if (!deckEl || typeof root.Reveal !== "function") return null;

    var deckId = shell.getAttribute("data-prez-id") || "";
    var transition = shell.getAttribute("data-prez-transition") || "slide";
    var speed = shell.getAttribute("data-prez-speed") || "default";
    var bgTransition = shell.getAttribute("data-prez-bg-transition") || "fade";
    var controls = shell.getAttribute("data-prez-controls") !== "false";
    var progress = shell.getAttribute("data-prez-progress") !== "false";
    var slideNumber = shell.getAttribute("data-prez-slide-number") !== "false";

    var plugins = [];
    if (typeof root.RevealNotes === "function") {
      plugins.push(root.RevealNotes);
    }

    var deck = new root.Reveal(deckEl, {
      embedded: true,
      keyboardCondition: "focused",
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
      width: 1280,
      height: 720,
      plugins: plugins,
    });

    shell._prezDeck = deck;
    if (deckId) registries[deckId] = { shell: shell, deck: deck };

    bindYouTubeFacades(shell);

    deck.initialize().then(function () {
      updateToolbarAndNotes(shell, deck);
      syncMediaOnSlide(deck.getCurrentSlide(), true);
      runTypewriter(deck.getCurrentSlide());
      if (root.DoxtrPrezZoom && typeof root.DoxtrPrezZoom.attachDeck === "function") {
        root.DoxtrPrezZoom.attachDeck(shell, deck);
      }

      if (shell._prezPendingSlide) {
        deck.slide(shell._prezPendingSlide.h, shell._prezPendingSlide.v);
        shell._prezPendingSlide = null;
      }
    });

    deck.on("slidechanged", function (ev) {
      if (ev.previousSlide) syncMediaOnSlide(ev.previousSlide, false);
      if (ev.currentSlide) {
        syncMediaOnSlide(ev.currentSlide, true);
        runTypewriter(ev.currentSlide);
      }
      updateToolbarAndNotes(shell, deck);
    });

    deck.on("fragmentshown", function (ev) {
      if (ev.fragment) runTypewriter(ev.fragment);
    });

    var prevBtn = shell.querySelector("[data-prez-action='prev']");
    var nextBtn = shell.querySelector("[data-prez-action='next']");
    var overviewBtn = shell.querySelector("[data-prez-action='overview']");
    var notesBtn = shell.querySelector("[data-prez-action='notes']");
    var fsBtn = shell.querySelector("[data-prez-action='fullscreen']");
    var linkBtn = shell.querySelector("[data-prez-action='copy-link']");
    var notesDrawer = shell.querySelector(".doxtr-prez-notes-drawer");

    if (prevBtn) prevBtn.addEventListener("click", function () { deck.prev(); shell.focus(); });
    if (nextBtn) nextBtn.addEventListener("click", function () { deck.next(); shell.focus(); });
    if (overviewBtn) overviewBtn.addEventListener("click", function () { deck.toggleOverview(); shell.focus(); });

    if (notesBtn && notesDrawer) {
      notesBtn.addEventListener("click", function () {
        notesDrawer.classList.toggle("is-open");
        notesBtn.setAttribute("aria-expanded", String(notesDrawer.classList.contains("is-open")));
        deck.layout();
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
        var idx = deck.getIndices();
        var link = buildDeepLinkUrl(window.location.href, deckId, idx.h, idx.v);
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(link).then(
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
          if (document.fullscreenElement !== shell && typeof shell.requestFullscreen === "function") {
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
        if (root.DoxtrPrezZoom && typeof root.DoxtrPrezZoom.handleEscape === "function") {
          if (root.DoxtrPrezZoom.handleEscape(deck.getCurrentSlide())) {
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

    if (typeof root.ResizeObserver === "function") {
      var ro = new root.ResizeObserver(function () {
        deck.layout();
      });
      ro.observe(shell);
    }

    return { shell: shell, deck: deck };
  }

  function bootAll() {
    if (typeof document === "undefined") return {};
    var registries = {};
    var shells = document.querySelectorAll(".doxtr-prez-shell[data-prez-id]");
    for (var i = 0; i < shells.length; i += 1) {
      initDeckShell(shells[i], registries);
    }

    var deepLink = parsePrezDeepLink(window.location.search, window.location.hash);
    if (deepLink && registries[deepLink.deckId]) {
      var entry = registries[deepLink.deckId];
      entry.shell._prezPendingSlide = { h: deepLink.h, v: deepLink.v };
      enterFullscreen(entry.shell, entry.deck, { fromDeepLink: true });
      if (entry.deck.isReady && entry.deck.isReady()) {
        entry.deck.slide(deepLink.h, deepLink.v);
      }
    }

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
        } else {
          entry.shell._prezPendingSlide = sRef;
        }
        enterFullscreen(entry.shell, entry.deck, { requestNative: true });
      });
    }

    document.addEventListener("fullscreenchange", function () {
      Object.keys(registries).forEach(function (id) {
        var item = registries[id];
        if (item && item.deck) item.deck.layout();
      });
    });

    window.addEventListener("doxtr:layoutchange", function () {
      Object.keys(registries).forEach(function (id) {
        var item = registries[id];
        if (item && item.deck) item.deck.layout();
      });
    });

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
