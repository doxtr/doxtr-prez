import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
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
