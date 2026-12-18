---
updated: 2026-12-18
sources:
  - https://www.figma.com/resource-library/web-design-trends/
  - https://madegooddesigns.com/web-design-trends-2026/
  - https://elementor.com/blog/web-design-trends-2026/
  - https://www.orbix.studio/blogs/web-design-trends
  - https://reallygooddesigns.com/web-design-trends-2026/
  - https://www.awwwards.com/websites/sites_of_the_day/
  - https://developer.chrome.com/blog/css-wrapped-2026
  - https://modern-css.com/reference/interop-2026/
refresh: /design trends (needs internet; rewrites ~/.modai/design/trends.md with sources)
---

# Current web design direction (December 2026)

Use these as a vocabulary, not a checklist. Pick the two or three moves that fit the brand and execute them well.
A site that uses every trend looks like a template.

## What award-level sites do now
- **Type is the hero.** Oversized display type carries the brand: `font-size: clamp(3.5rem, 11vw, 10rem)`,
  tight leading (0.9–1.0) and tracking (-0.02em to -0.04em), one expressive display face plus one quiet text face.
  Mix weights or italic within one headline for rhythm. Big numerals and outlined words work as graphic elements.
- **Committed colour.** Either a confident, saturated accent on a calm base ("dopamine" pops, retro warmth) or a
  deliberately restrained palette with one striking accent. Never five equal colours. Dark mode is expected.
- **Bento and editorial grids.** Content in asymmetric bento tiles (`grid-template-areas`, mixed spans) or an
  editorial layout with a wide text column, pull quotes and marginal notes. Break the grid once, on purpose.
- **Tactile surfaces.** Subtle grain/noise (SVG `feTurbulence` as a data URI), soft radial or mesh gradients,
  paper and print textures. Glass only where it serves legibility.
- **Motion with restraint.** Scroll-driven reveals and parallax with `animation-timeline: view()` (now cross-browser,
  Interop 2026), view transitions for theme or state changes, micro-interactions on hover and focus. Always honour
  `prefers-reduced-motion`.
- **Signature moment.** One memorable, brand-true interaction or visual: a marquee of today's bakes, a sunrise
  gradient that brightens as you scroll, a sticky "out of the oven at" clock. This is what people remember.
- **Illustration over stock.** Inline SVG shapes, icons, hand-drawn-style marks or CSS art instead of generic photos.
- **Accessible and light.** Contrast ≥ 4.5:1 for text, visible focus, 44px targets, semantic landmarks, at most two
  web font families with `display=swap`, no autoplay video, total page weight small. Accessibility is design quality.

## What now looks dated
Centred hero + three identical cards + footer; stock-photo hero with a dark overlay; generic purple-blue gradients;
glassmorphism everywhere; drop shadows on everything; lorem ipsum or "Feature 1/2/3"; system-font-only pages for a
brand that needs personality.

## Recipes that work in a static page

```css
/* Fluid display type */
h1 { font-family: var(--display); font-size: clamp(3.5rem, 11vw, 10rem); line-height: .92; letter-spacing: -.035em; }

/* Grain overlay without an image file */
body::before { content: ""; position: fixed; inset: 0; pointer-events: none; opacity: .07; z-index: 1;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.8' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E"); }

/* Scroll-driven reveal with a safe fallback */
@supports (animation-timeline: view()) {
  .reveal { animation: rise linear both; animation-timeline: view(); animation-range: entry 0% cover 30%; }
  @keyframes rise { from { opacity: 0; transform: translateY(2.5rem); } }
}
@media (prefers-reduced-motion: reduce) { .reveal { animation: none; } }

/* Bento grid */
.bento { display: grid; gap: 1rem; grid-template-columns: repeat(6, 1fr); }
.bento > :nth-child(1) { grid-column: span 4; grid-row: span 2; }
.bento > :nth-child(2), .bento > :nth-child(3) { grid-column: span 2; }
@media (max-width: 760px) { .bento { grid-template-columns: 1fr; } .bento > * { grid-column: auto !important; grid-row: auto !important; } }

/* Marquee */
.marquee { overflow: hidden; } .marquee > div { display: flex; gap: 3rem; width: max-content; animation: slide 30s linear infinite; }
@keyframes slide { to { transform: translateX(-50%); } }

/* Theme change with a view transition */
/* document.startViewTransition ? document.startViewTransition(() => toggle()) : toggle(); */
```

Fonts that read as current (Google Fonts, pick one display + one text): Fraunces, Instrument Serif, Playfair Display,
DM Serif Display, Bricolage Grotesque, Space Grotesk, Syne, Unbounded, Clash-like "Familjen Grotesk"; text: Inter,
DM Sans, Manrope, Source Serif 4. Load with `<link rel="preconnect">` and `&display=swap`.
