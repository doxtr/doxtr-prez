# Changelog

All notable changes to `doxtr-prez` will be documented in this file.

## [0.1.1] - 2026-12-14

### Fixed
- Fixed fatal UMD wrapper argument passing in `doxtr-prez-player.js` (`factory(root)`) and `doxtr-prez-zoom.js` (`ReferenceError: root is not defined`) that broke embedded Reveal initialization, toolbar button handlers, fullscreen toggling, and `:prez-link:` / `?prez=` / `#prez:` deep-linking in browsers.
- Improved iPad / Safari touch and fullscreen reliability: `100dvh`/`100dvw` cinema sizing, `flex: 1 1 0%; min-height: 0` viewport framing so the toolbar and **Exit Fullscreen** remain visible above `env(safe-area-inset-bottom)`, `webkitRequestFullscreen` / `webkitfullscreenchange` fallback, `focus({ preventScroll: true })`, `touch-action: manipulation`, coarse-pointer hit targets, safe `readyState` seek deferral on media elements, and `hashchange` deep-link support.
- Added `data-no-lightbox="true"` to `.doxtr-prez-shell` so host lightbox scripts do not intercept taps inside embedded slides.
- Fixed `:scenario:`, `:step:`, and `:page:` options on `.. slide-diagram::` and `.. zoom-step::` to resolve board targets in HTML zoom tours, Beamer PDF, EPUB3, and Confluence.

## [0.1.0] - 2026-12-14

### Added
- Embedded and standalone presentation directives (`.. presentation::`, `.. deck::`, `.. prez::`, `.. slide::`, `.. slide-diagram::`, `.. zoom-step::`, `.. slide-video::`, `.. slide-audio::`, `.. slide-youtube::`, `.. slide-columns::`, `.. slide-column::`, `.. slide-box::`, `.. fragment::`, `.. notes::`, `.. slide-text::`) and roles (`:slide-fx:`, `:prez-link:`, `:prez:`).
- Vendored Reveal.js v5.2.0 offline HTML presentation engine with inline page embedding, `F`/toolbar fullscreen mode, and `?prez=<id>` / `#prez:<id>` fullscreen deep-linking.
- Interactive diagram layer-zoom & camera focus engine (`doxtr-prez-zoom.js`) with first-class D2 multi-board drill-down, draw.io pages/layers, Mermaid, PlantUML, Graphviz, SVG, and raster ROI zoom.
- Three-level slide transition cascade (`conf.py` global -> deck local-global -> slide local) across HTML and Beamer PDF page transitions.
- Real LuaLaTeX Beamer sub-compilation styled by active Doxtr themes (`aubergine`, `solarized`, `grid`, `lcars`, `core`) in light and dark modes, with `frames`, `pages`, and `handout` embedding in Sphinx PDF manuals.
- Standalone `prez-beamer` Sphinx builder and `doxtr-prez` CLI (`export-pdf`, `list`).
- EPUB3-compliant XHTML5 + CSS rendering with zero JS and Apple Books dark-mode support.
- Confluence article flattening (`PrezConfluencePostTransform`) with `article` and `panels` modes, collapsible speaker notes, and standalone SVG diagrams.
