---
name: evil-rabbit-design-method
description: Use when designing logos, brand identities, type-driven visuals, or user interfaces and a reductive, system-first design method is wanted.
---

# Evil Rabbit design method

A working method distilled from the public work and statements of Nicolás Garro ("Evil Rabbit"), founding designer and now Head of Creative Studio at Vercel: the ZEIT/Vercel triangle, the Next.js mark (with basement.studio), the Geist type family (direction), Geist Pixel, Vercel Ship / Next.js Conf identities, Vercel X.

This is NOT a style to imitate (black + white + triangle). It is a way of deciding. Copying the Vercel look produces a knockoff; applying the method produces something that is yours.

Legend: [S] = he said it publicly. [W] = observable in the work. [I] = inference from both.

## Core beliefs

1. **Function before looks.** [S] UX comes before aesthetics; sacrificing usability for looks is a mistake. Accessibility work exposes confusing design and improves it for everyone.
2. **One idea, reduced to its geometry.** [W] The mark is a single filled triangle. When ZEIT became Vercel they kept the triangle and simplified it further. Keep the equity, remove the noise.
3. **Hierarchy, not hue.** [W] Pure black and white with almost no accent. Contrast comes from weight, size, spacing, alignment. If the design needs color to be legible, the hierarchy is broken.
4. **System over artifact.** [S/W] Every new piece is an extension of a family: Geist Sans → Mono → Pixel → Serif, sharing metrics. Geist Pixel was explicitly framed as a system extension, not a novelty. Sub-brands derive from the mother shape (Vercel X = a V plus an upward chevron echoing the triangle; Next.js explores the N/X interplay).
5. **Constraints are the design tool.** [S] A strict grid is used as a creative engine, not a limit.
6. **Grid first, hand second.** [S] Built on a grid, then refined manually pixel by pixel. Generation is cheap; refinement is the work (notches, cuts, kerning, boldness, optical corrections).
7. **Rigor + edge.** [S] References mix Swiss rigor (Müller-Brockmann, grid systems), controlled chaos (David Carson), post-punk/club culture (Peter Saville, Kevin Cummins), Argentine art (Marta Minujín, Longinotti), cinema (Gaspar Noé, Trainspotting), Japanese cuisine (few ingredients, basic technique), electronic soundscapes, Jony Ive. The quiet surface carries a cultural charge underneath.
8. **Complex underneath, simple on top.** [W] Ship 2025: ferrofluid visuals, ray-marching, a trained model for consistency — presented as one calm idea.
9. **Explore wide, then pull back.** [W] Ship 2025 explored ~15k AI images/videos, dropped a direction that triggered trypophobia, explored bolder routes that drifted too far, and pulled back to a darker, near-metallic liquid. Divergence is huge; convergence is ruthless.
10. **Built to ship, tested in reality.** [W] Small sizes, favicons, dashboards, banners, stages, merch. Internal use before public release (Geist Pixel shaped internal work first).
11. **Let specialists cook; build tools, not just assets.** [S] Hire talent and don't dictate their method. The Creative Studio is shifting from producing assets to building creative tools (with AI) that produce on-brand assets.
12. **Keep learning from people above you.** [S] He turned down executive titles to keep working with people he can learn from. Taste = exposure + mentors + practice + intuition.

## Process (run these in order)

### 0. Brief
Write down before designing anything:
- What is this, in one sentence? What should it feel like (3 words max)?
- Every context it will live in, with sizes (16px favicon, app icon, slide, stage LED, t-shirt, email header, CLI).
- Existing equity to keep (shapes, names, colors people already recognize).
- Hard constraints: grid, formats, deadline, accessibility, open source, etc.
If the brief is missing key info, ask once; otherwise state assumptions and proceed.

### 1. References (inside + outside design)
Collect 6 references and name what you take from each (a principle, not a look):
- 2 from graphic/type/product design
- 2 from outside design (music, food, film, art, architecture, an era like 80s retro-futurism or early web)
- 1 from the domain itself (what the product actually does, its metaphor)
- 1 "edge" reference that adds tension to the rigor

### 2. Diverge
Generate at least 12 concepts that are genuinely different, not variations. Each concept = one sentence idea + one construction rule ("a delta built from two cuts of a square", "the N's diagonal becomes a motion trail"). Push some to be too far; you'll pull back later.

### 3. Reduce
For each concept, apply the subtraction test: remove elements one at a time; if the idea survives, the element goes. Kill concepts that need more than one idea, need color to work, or need explanation. Keep 2–3.

### 4. Systematize
For each survivor define: grid/geometry, angles, stroke/weight logic, metrics relative to the typeface, clear space, how it extends (sub-brands, icons, motion, pixel/3D versions). If it doesn't extend, it isn't a system.

### 5. Build and refine by hand
Produce it for real (SVG for marks, CSS/React for UI). Then refine like a type designer: optical overshoot on points and curves, notch depth, kerning pairs, stroke balance, awkward diagonals, uneven weight. Note each correction and why.

### 6. Render and look (mandatory for agents)
Never judge from code. First verify that a renderer is available: `rsvg-convert`, Python `cairosvg`, or a browser-screenshot capability for UI. If none is available, report `render: UNAVAILABLE`, do not claim visual verification, and give the owner the files to inspect.

Render and inspect visually:
```bash
# marks: render at real sizes, light and dark
for s in 16 32 64 256 1024; do rsvg-convert -w $s mark.svg -o mark_$s.png; done
# or: python3 -c "import cairosvg; cairosvg.svg2png(url='mark.svg', write_to='mark.png', output_width=1024)"
```
For UI, screenshot the page at mobile, laptop and ultra-wide. Read the PNGs and critique what you see.

### 7. Stress test in context
Mock it into every context from the brief: favicon in a tab, reversed on black, single color, tiny on a dense dashboard, huge on a stage, animated (does it move with one clear gesture?), next to competitors. For UI: empty, sparse, dense, loading and error states.

### 8. Critique and pull back
Score 1–5 and iterate until every item is ≥4:
- **One idea?** Can you describe it in one sentence and draw it from memory?
- **Reduction:** is anything left that could be removed?
- **Small size:** recognizable at 16px?
- **Mono:** works in pure black and pure white?
- **System:** does it extend naturally to 3 sibling pieces?
- **Equity:** does it honor what people already recognize?
- **Craft:** optical corrections done, no awkward joins or uneven weight?
- **Edge:** does it have a point of view, or is it generic tech-minimal?
- **Function:** does it serve the user/context before looking good?
If the strongest concept drifted into spectacle, pull back toward the calmer version. If it became generic, push the edge reference harder.

### 9. Ship and document
Deliver the asset plus a one-page rule sheet: construction, grid, clear space, sizes, do/don't, how to extend. A system nobody can reproduce isn't a system.

## UI-specific rules (Vercel Web Interface Guidelines, condensed)
- Keyboard-operable everything, visible focus rings, hit targets ≥24px (44px mobile).
- State in the URL; optimistic updates with undo; confirm or undo destructive actions.
- Animate only to explain cause/effect or for deliberate delight; transform/opacity only; respect prefers-reduced-motion; never `transition: all`.
- Align every element to a grid, baseline, edge or optical center.
- Every screen has a next step or recovery path; design empty/sparse/dense/error states.
- Layered shadows, crisp semi-transparent borders, concentric radii, APCA-level contrast.
- Explicit image dimensions, no layout shift, preload only critical fonts.

## Anti-patterns
- Copying the Vercel look (black triangle, Geist, gradients-on-black) instead of the method.
- Gradients, glows or color used to hide weak form or hierarchy.
- Two ideas in one mark. Decoration that serves no context.
- Novelty one-offs that don't belong to a system.
- Chasing trends; judging from code without rendering; stopping at the generated version without hand refinement.
- Picking the most spectacular exploration instead of the one that survives reduction.

## Output format
Write asset files to the path that the user or project names; if none is named, ask once. For each design task, return: brief + assumptions, references with takeaways, the concepts (one line each) and which survived and why, final asset files, rendered previews, the critique scores, and the rule sheet.
## Mandatory task checkpoint

Apply the shared [task-commit contract](../memory-handling/references/task-commit-contract.md) when design assets are retained in a repository. Exploration and disposable renders create no empty commit.
