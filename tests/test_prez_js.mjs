import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const player = require("../src/doxtr_prez/static/doxtr-prez-player.js");
const zoom = require("../src/doxtr_prez/static/doxtr-prez-zoom.js");

test("parsePrezDeepLink parses query and hash fullscreen deep links", () => {
  assert.deepEqual(player.parsePrezDeepLink("?prez=platform-arch&slide=2.1", ""), {
    deckId: "platform-arch",
    h: 2,
    v: 1,
    source: "query",
  });

  assert.deepEqual(player.parsePrezDeepLink("", "#prez:roadmap/3"), {
    deckId: "roadmap",
    h: 3,
    v: 0,
    source: "hash",
  });

  assert.equal(player.parsePrezDeepLink("?foo=bar", "#heading-1"), null);
});

test("buildDeepLinkUrl constructs clean fullscreen deep link", () => {
  const url = player.buildDeepLinkUrl("https://docs.example.org/guide/arch.html#sec", "arch-deck", 4, 1);
  assert.equal(url, "https://docs.example.org/guide/arch.html?prez=arch-deck&slide=4.1");

  const rootUrl = player.buildDeepLinkUrl("https://docs.example.org/guide/arch.html", "arch-deck", 0, 0);
  assert.equal(rootUrl, "https://docs.example.org/guide/arch.html?prez=arch-deck");
});

test("resolveTransitionCascade honors slide > deck > global", () => {
  assert.equal(player.resolveTransitionCascade("convex", null, null), "convex");
  assert.equal(player.resolveTransitionCascade("convex", "zoom", null), "zoom");
  assert.equal(player.resolveTransitionCascade("convex", "zoom", "none"), "none");
  assert.equal(player.resolveTransitionCascade("slide", "fade", "zoom-in fade-out"), "zoom-in fade-out");
});

test("encodeD2ShapeClass base64 encodes D2 shape identifiers", () => {
  assert.equal(zoom.encodeD2ShapeClass("api"), "YXBp");
  assert.equal(zoom.encodeD2ShapeClass("router_deep"), "cm91dGVyX2RlZXA=");
});

test("parsePercentRect and computeCameraTransform calculate centered zoom", () => {
  const rect = zoom.parsePercentRect("25%, 25%, 50%, 50%");
  assert.deepEqual(rect, { x: 0.25, y: 0.25, w: 0.5, h: 0.5 });

  const cam = zoom.computeCameraTransform(
    { left: 0, top: 0, width: 1000, height: 600 },
    { left: 400, top: 200, width: 200, height: 200 },
    0.1
  );
  assert.ok(cam.scale > 1.5 && cam.scale <= 8);
  assert.ok(Number.isFinite(cam.tx) && Number.isFinite(cam.ty));
});

test("breadcrumb stack push and pop maintain clean navigation hierarchy", () => {
  let stack = [{ boardId: "root", label: "Overview" }];
  stack = zoom.pushBreadcrumb(stack, "layers.api_detail", "API Detail");
  stack = zoom.pushBreadcrumb(stack, "layers.api_detail.router_deep", "Router Deep");
  assert.equal(stack.length, 3);

  // Clicking an ancestor truncates back to that level.
  stack = zoom.pushBreadcrumb(stack, "layers.api_detail", "API Detail");
  assert.equal(stack.length, 2);

  stack = zoom.popBreadcrumb(stack);
  assert.equal(stack.length, 1);
  assert.equal(stack[0].boardId, "root");
});

test("browser UMD bootAll initializes Reveal, wires buttons, fullscreen & deep-links without ReferenceError", () => {
  function makeClassList(initial = []) {
    const set = new Set(initial);
    return {
      add: (...xs) => xs.forEach((x) => set.add(x)),
      remove: (...xs) => xs.forEach((x) => set.delete(x)),
      toggle: (x) => {
        if (set.has(x)) {
          set.delete(x);
          return false;
        }
        set.add(x);
        return true;
      },
      contains: (x) => set.has(x),
    };
  }

  function makeEl(tag, attrs = {}, cls = []) {
    const listeners = {};
    const attrMap = new Map(Object.entries(attrs));
    const el = {
      tagName: tag.toUpperCase(),
      classList: makeClassList(cls),
      style: { getPropertyValue: () => "16 / 9" },
      textContent: "",
      innerHTML: "",
      children: [],
      _attrs: attrMap,
      getAttribute: (k) => (attrMap.has(k) ? attrMap.get(k) : null),
      setAttribute: (k, v) => attrMap.set(k, String(v)),
      hasAttribute: (k) => attrMap.has(k),
      addEventListener: (ev, fn) => {
        listeners[ev] = listeners[ev] || [];
        listeners[ev].push(fn);
      },
      dispatch: (evName, evObj = {}) => {
        const list = listeners[evName] || [];
        const event = {
          preventDefault: () => {},
          target: el,
          ...evObj,
        };
        list.forEach((fn) => fn.call(el, event));
      },
      focus: () => {},
      querySelector: () => null,
      querySelectorAll: () => [],
    };
    return el;
  }

  const prevBtn = makeEl("button");
  const nextBtn = makeEl("button");
  const overviewBtn = makeEl("button");
  const notesBtn = makeEl("button");
  const fsBtn = makeEl("button");
  const linkBtn = makeEl("button");
  const counterEl = makeEl("span");
  const notesDrawer = makeEl("div", {}, ["doxtr-prez-notes-drawer"]);
  const toastEl = makeEl("div", {}, ["doxtr-prez-cinema-toast"]);
  const deckEl = makeEl("div", {}, ["reveal", "doxtr-prez-deck"]);
  const inlineLink = makeEl("a", { "data-prez-target": "demo-deck", "data-prez-slide": "2.1" }, [
    "doxtr-prez-link",
  ]);

  const shell = makeEl(
    "div",
    {
      "data-prez-id": "demo-deck",
      "data-prez-transition": "slide",
      "data-prez-speed": "default",
      "data-prez-bg-transition": "fade",
      "data-prez-controls": "true",
      "data-prez-progress": "true",
      "data-prez-slide-number": "true",
    },
    ["doxtr-prez-shell"]
  );
  shell.querySelector = (sel) => {
    const map = {
      ".doxtr-prez-deck": deckEl,
      "[data-prez-action='prev']": prevBtn,
      "[data-prez-action='next']": nextBtn,
      "[data-prez-action='overview']": overviewBtn,
      "[data-prez-action='notes']": notesBtn,
      "[data-prez-action='fullscreen']": fsBtn,
      "[data-prez-action='copy-link']": linkBtn,
      ".doxtr-prez-counter": counterEl,
      ".doxtr-prez-notes-drawer": notesDrawer,
      ".doxtr-prez-cinema-toast": toastEl,
    };
    return map[sel] || null;
  };
  shell.querySelectorAll = () => [];

  const calls = [];
  let slideIdx = { h: 0, v: 0 };
  function FakeReveal(el, cfg) {
    calls.push({ type: "newReveal", el, touch: cfg.touch });
    return {
      isReady: () => true,
      initialize: () => Promise.resolve(),
      on: () => {},
      next: () => {
        slideIdx.h += 1;
        calls.push({ type: "next" });
      },
      prev: () => {
        slideIdx.h = Math.max(0, slideIdx.h - 1);
        calls.push({ type: "prev" });
      },
      slide: (h, v) => {
        slideIdx = { h, v };
        calls.push({ type: "slide", h, v });
      },
      toggleOverview: () => calls.push({ type: "overview" }),
      layout: () => calls.push({ type: "layout" }),
      getIndices: () => slideIdx,
      getTotalSlides: () => 5,
      getCurrentSlide: () => null,
    };
  }

  const docListeners = {};
  const fakeDoc = {
    readyState: "loading",
    documentElement: { classList: makeClassList(), getAttribute: () => "light" },
    body: { classList: makeClassList() },
    fullscreenElement: null,
    webkitFullscreenElement: null,
    addEventListener: (ev, fn) => {
      docListeners[ev] = docListeners[ev] || [];
      docListeners[ev].push(fn);
    },
    querySelectorAll: (sel) => {
      if (sel === ".doxtr-prez-shell[data-prez-id]") return [shell];
      if (sel === "a.doxtr-prez-link[data-prez-target]") return [inlineLink];
      return [];
    },
  };

  const ctx = {
    Reveal: FakeReveal,
    RevealNotes: function FakeNotes() {},
    ResizeObserver: function FakeRO() {
      this.observe = () => {};
    },
    CSS: { escape: (x) => x },
    document: fakeDoc,
    location: { href: "https://example.org/prez.html", search: "", hash: "" },
    history: { replaceState: () => {} },
    navigator: {},
    requestAnimationFrame: (fn) => fn(),
    setTimeout,
    clearTimeout,
    setInterval: () => 1,
    clearInterval: () => {},
    URL,
    URLSearchParams,
    console,
  };
  ctx.window = ctx;
  ctx.globalThis = ctx;
  vm.createContext(ctx);

  const zoomSrc = fs.readFileSync(
    path.resolve(__dirname, "../src/doxtr_prez/static/doxtr-prez-zoom.js"),
    "utf8"
  );
  const playerSrc = fs.readFileSync(
    path.resolve(__dirname, "../src/doxtr_prez/static/doxtr-prez-player.js"),
    "utf8"
  );
  vm.runInContext(zoomSrc, ctx);
  vm.runInContext(playerSrc, ctx);

  // Trigger DOMContentLoaded
  (docListeners.DOMContentLoaded || []).forEach((fn) => fn());

  assert.ok(shell._prezDeck, "shell._prezDeck should be initialized");
  nextBtn.dispatch("click");
  assert.equal(slideIdx.h, 1);
  prevBtn.dispatch("click");
  assert.equal(slideIdx.h, 0);
  overviewBtn.dispatch("click");
  assert.ok(calls.some((c) => c.type === "overview"));
  notesBtn.dispatch("click");
  assert.equal(notesDrawer.classList.contains("is-open"), true);
  fsBtn.dispatch("click");
  assert.equal(shell.classList.contains("is-cinema"), true);
  fsBtn.dispatch("click");
  assert.equal(shell.classList.contains("is-cinema"), false);
  inlineLink.dispatch("click");
  assert.deepEqual(slideIdx, { h: 2, v: 1 });
  assert.equal(shell.classList.contains("is-cinema"), true);
});
