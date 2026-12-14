# Changelog

All notable changes to `doxtr-prez` will be documented in this file.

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
