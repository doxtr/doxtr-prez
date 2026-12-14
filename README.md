# doxtr-prez

Embed rich, theme-aware presentations directly inside Sphinx & Doxtr documentation — rendered across HTML (Reveal.js v5 + interactive diagram layer zoom + fullscreen deep-linking), PDF via LuaLaTeX Beamer, EPUB3, and Confluence (article flattening).

## Quick Example

```rst
.. presentation:: Platform Architecture Walkthrough
   :id: platform-arch
   :transition: slide

   .. slide:: System Overview
      :layout: title
      :background-color: dd:primary

      .. slide-text:: Meridian Core
         :effects: gradient,glow

   .. slide:: Deep Dive: D2 Multi-Layer Diagram

      .. slide-diagram:: diagrams/arch.d2
         :mode: tour

         .. zoom-step::
            :focus: api
            :caption: Focus on the API Gateway

         .. zoom-step::
            :layer: layers.api_detail
            :caption: Drill into API Gateway internals
```

Link directly to fullscreen presentation mode anywhere in your docs:

```rst
:prez-link:`Launch Fullscreen Deck <platform-arch>`
```
