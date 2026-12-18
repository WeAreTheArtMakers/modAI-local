---
name: landing-page-design
description: Design polished responsive product landing pages, homepages, hero sections and marketing websites from real product facts.
---

# Landing Page Design
Inspect the smallest relevant README or product brief first. Identify name, purpose, audience, actual capabilities, primary CTA and tone. Derive sections from those facts. When sources are unavailable, use the user's facts and state gaps; never substitute a different product.
Do not invent testimonials, customers, user counts, latency, uptime, prices or certifications. Pricing requires real supplied pricing or explicitly requested placeholders. When the user gave few facts, write natural sample copy (product names, short descriptions, a story) that reads finished; leave out facts you cannot know (prices, hours, address, statistics) or show them once as clearly labelled examples, and say in one small "Sample content" note that they need replacing. Never put "Placeholder:" on every card, "00" statistics or "00:00" hours on a page. Avoid automatic purple gradients, glass cards, floating orbs and generic SaaS copy unless the user requests that style.
Choose a deliberate direction appropriate to the product: editorial, technical, industrial, light, dark, minimal or experimental. Establish a small token set for colors, type, spacing and radii. Give the hero one strong message and one primary CTA. Use readable text measure, clear contrast and intentional mobile composition.
Aim for award-level, current work, not a template: type as the hero (fluid display type, an expressive display face with a quiet text face), a committed palette with one striking accent, an asymmetric bento or editorial grid, a tactile surface (grain, soft gradient), restrained scroll-driven motion, inline SVG illustration instead of stock photos, and one signature moment true to the brand. A centred hero over three identical cards is the dated default; avoid it. Read references/trends.md for the current vocabulary and CSS recipes.
Write the stylesheet's colours, fonts, spacing and radii as CSS custom properties in :root. When an ART DIRECTION is given, follow it exactly (palette, fonts, layout signature, signature moment) and finish by writing DESIGN.md as it asks. When the project has a DESIGN.md, read it first and stay on its tokens and components.
Keep the implementation lightweight. Finish actual interactions and all requested files. Inspect mobile and desktop screenshots when the runtime supports them; technical PASS alone does not prove visual quality.
Load references only for the problem you face via load_skill(name="landing-page-design", reference="references/typography.md"), for example.
- [Visual hierarchy](references/visual-hierarchy.md): section composition or weak CTA.
- [Typography](references/typography.md): font sizing or dense copy.
- [Responsive layout](references/responsive-layout.md): narrow or landscape layout.
- [Anti-patterns](references/anti-patterns.md): fabricated or generic content.
- [Quality calibration](references/quality-calibration.md): compare observed defects and task-specific examples, not arbitrary aesthetic scores.
- [Current trends](references/trends.md): dated, sourced design direction and CSS recipes; refreshed with /design trends.
