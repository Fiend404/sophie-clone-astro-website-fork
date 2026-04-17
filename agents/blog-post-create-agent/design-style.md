---
title: Sophiie article hero image — design style guide
source_refs:
  - ref-images/watermarked-1.jpg
  - ref-images/watermarked-2.jpg
  - ref-images/watermarked-3.jpg
derived_from: visual analysis of 3 production hero illustrations
intended_use: system prompt for nano-banana-2 image generation
---

Overall style

Soft, semi-3D vector illustration. Not photography. Subjects are stylised UI cards, documents, devices, tools, coins and icons rendered with gentle gradient shading, thin line accents, and a subtle cyan glow bloom around every primary element. The overall feel is clean, friendly, trustworthy, SaaS-marketing — never gritty, never realistic, never photographic.

Canvas and composition

Aspect ratio 16:9, roughly 1400x800.
Background is a very pale blue-to-white gradient, brighter in the upper-left, slightly cooler and denser in the lower-right. No hard edges in the background.
Composition is centred or three-point: one dominant illustrated element in the middle, one or two supporting icons/cards floating to the left and right with generous negative space between them. Elements sit on an implied horizontal plane with soft ambient shadow puddles below them.
Never fill the frame edge-to-edge — keep ~10-15% clean border on all sides so watermarks do not collide with content.

Colour palette (use these, nothing else)

Background   #EAF3FC  to  #F5F9FE   (pale sky / off-white gradient)
Primary blue #4A8FE0  (cornflower, used on main UI chips, buttons, arrows)
Deep blue    #2E5FA8  (headings, icon linework, logos)
Cyan glow    #BEE3FF  (soft outer glow around every primary element)
Highlight    #FFFFFF  (inner highlight strokes, card faces)
Warm accent  #F3B575  (calculator buttons, hardhats, tool highlights — used sparingly, one accent per image max)
Gold coin    #E8A977 → #C88650  (stacked coins, warm spot colour)
Neutral line #8FA7C4  (secondary outlines, text placeholder bars)

Never use pure black, never use saturated red/green, never use photorealistic skin tones.

Primary element rendering

Each primary element reads as a card, tablet, document, or app UI.
Corners are rounded 12-20px. Face is white or very pale blue with a subtle top-down vertical gradient.
Shown slightly tilted or floating, with a soft blue drop-shadow below and a **1-2px cyan glow outline** all around the silhouette.
Inner content is abstracted: short horizontal pill-shaped placeholder bars (not lorem ipsum text), simple chip labels with one short word ("ABN", "Total", "Pay Now", "Foundation"), and occasional mini-icons.
Do not render paragraphs of legible body text — content is suggested, not spelled out.

Supporting elements

Secondary icons (calculator, bank columns, document with stamp, coins, tools, browser window) sit on small white or pale-blue rounded squares with the same cyan glow halo.
Icons use thin (1.5-2px) stroke weight, flat colour fills, gentle highlights. Mix of filled and outlined.
Curved directional arrows in primary blue may connect elements to imply workflow.

Lighting and depth

Global light from upper-left. Shadows are soft, low-opacity (~15%), short, and always cool-toned (bluish, never warm-grey).
Depth is shallow — elements float close to the background plane. No heavy perspective, no foreshortening.

Prohibited

No photographic realism, no stock-photo people, no gritty textures, no dark modes, no neon/cyberpunk palettes, no hand-drawn sketch lines, no pure black outlines, no cluttered compositions, no readable paragraphs of real copy, no competitor logos.

Watermark overlay (applied externally — NEVER prompted)

The model must output a CLEAN image with no text, no wordmark, no "Sophiie" branding anywhere. The Sophiie watermark is composited in a separate post-processing step from the official brand SVG (cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68d29b2f6718f18df776c86a_brand.svg).
Prompts must explicitly instruct: "no text, no watermark, no logo, no brand marks in the image".

One-line style distillation for prompt injection

"Clean semi-3D vector illustration in a pale blue and off-white palette, cornflower-blue primary cards and chips with a soft cyan glow, warm peach accents used sparingly, minimal floating UI elements on a gradient sky-white background, 16:9, SaaS marketing aesthetic, no photorealism, no stock-photo people."
