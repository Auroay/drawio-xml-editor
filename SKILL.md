---
name: drawio-xml-editor
description: Generate and incrementally edit diagrams.net / draw.io `.drawio` XML files with a layout-spec-first workflow that prioritizes visual fidelity, relative spacing, text hierarchy, and consistent perspective when recreating architecture diagrams from screenshots, PDFs, papers, or text requirements. Use when Codex must produce or modify a real diagrams.net XML file instead of a screenshot or a semantically similar mockup.
---

# Draw.io XML Editor

## Overview

Use this skill when the user wants a real `.drawio` / diagrams.net file that can be reopened and edited in draw.io. For reference-image recreation, prioritize layout fidelity over semantic restatement.

Hard rule:

> The goal is not to redraw the same semantics. The goal is to recreate the reference figure's layout rhythm, relative sizing, typography, notation, and connector geometry as closely as draw.io allows.

Use this priority order:

1. Recover the global layout and centerline flow.
2. Recover relative sizes and spacing.
3. Recover text hierarchy, font families, and annotation alignment.
4. Recover formulas, symbols, and notation using math-aware text when needed.
5. Recover local styling details and connector routing.
6. Recover semantic completeness without breaking the visual system.

Do not place elements by rough intuition. Produce a normalized layout spec first, then render draw.io XML from the spec.

## Three-Stage Workflow

### Stage 1: Recover a layout spec

Before touching XML, write a normalized layout spec that captures:

- canvas size
- shared style tokens
- node bounding boxes
- node categories
- layer counts for stacked blocks
- text anchors
- text tiers and font-family choices
- connector anchors
- connector routes
- relative layout constraints

Use `references/layout-spec.md` as the contract. For paper-style CNN diagrams, start from `references/paper-architecture-example.json`.

Hard rule:

> The goal is not to express the same meaning. The goal is to recreate the layout, proportions, text hierarchy, spacing system, and perspective language as closely as draw.io allows.

### Stage 2: Render from a fixed visual vocabulary

Use a small fixed token set instead of inventing per-node styling:

- `stack_block`
- `small_stack`
- `flat_box`
- `vertical_bar`
- `title_text`
- `body_text`
- `caption_text`
- `formula_text`
- `connector_arrow`

All stacked blocks must share the same perspective direction and layer offsets. All titles must use one font tier. All body text and captions must use stable smaller tiers. Formula-like text must be rendered as notation, not flattened into ASCII prose. Arrows must connect to visually centered anchors, not arbitrary corners.

### Stage 3: Validate and only then finalize XML

Run these commands as needed:

```bash
python scripts/drawio_xml_tool.py lint-layout spec.json
python scripts/drawio_xml_tool.py render-layout spec.json --output working.drawio
python scripts/drawio_xml_tool.py validate working.drawio
python scripts/drawio_xml_tool.py rewrite working.drawio --output final.drawio --format compressed
```

Do not hand-edit compressed `<diagram>` payloads. Rewrite them to uncompressed XML, edit, validate, then optionally compress again.

## Layout Rules

### Global flow

- Keep the main path on a stable horizontal centerline.
- Treat `Input -> Conv1 -> Conv2 -> Conv3 -> GAP -> Concat -> FC -> Softmax` as visual stations, not just semantic nodes.
- Do not average-distribute stations across the full canvas. Match the reference rhythm instead.

### Geometry

- Use shared `stack_dx` and `stack_dy` for every stacked block.
- Change width, height, and layer count by module, but do not change the perspective direction per module.
- Keep small anchor nodes such as `GAP`, `Concat`, `FC`, and `Softmax` visually distinct from the main convolution blocks.
- Keep condition branches visually secondary.

### Typography

- Center titles on their owning module.
- Use one consistent title size tier.
- Use one consistent body size tier.
- Use consistent font families per tier instead of one generic fallback everywhere.
- Keep title offset and body offset consistent across equivalent modules.
- Do not expand module geometry just to fit text. Move or wrap text instead.
- Treat captions and formula blocks as first-class annotations when the reference uses them.
- If the reference uses mathematical notation, preserve it with math-aware text instead of approximated plain text.

### Connectors

- Default to centered anchors on the left, right, top, or bottom face.
- Keep horizontal flow arrows visually straight unless the reference clearly bends them.
- Prefer explicit `route` declarations in the spec for branch and feedback lines.
- Use orthogonal or elbow routing for branch lines when the reference is boxy; do not allow accidental bends.
- Use identical line width and arrowhead size across the diagram.

## Relative Constraint Rules

Express important relationships directly in the spec. Typical examples:

- `conv1` sits to the right of `input` with a controlled horizontal gap.
- `conv2` and `conv3` remain on the same main centerline as `conv1`.
- `gap` is shorter and lighter than `conv3`.
- `concat` sits close to `gap`.
- `condition_branch` anchors below `concat` and feeds upward.
- `fc` is the tallest and thinnest dominant vertical bar on the right side.
- `softmax` is thinner and shorter than `fc`.

If the task is an incremental edit on an existing `.drawio` file, produce the target sub-layout spec first and then patch the XML to match it.

## Self-Check Gate

Before final output, run a visual-consistency self-check with `lint-layout`. If the report shows warnings on the core visual constraints, revise the spec before rendering final XML.

Check these points explicitly:

1. Is the main flow aligned on a consistent horizontal path?
2. Do all stacked blocks share one perspective direction?
3. Are title, body, caption, and formula font tiers consistent?
4. Are formulas and symbols rendered with proper notation instead of plain-text approximations?
5. Are text blocks centered and offset consistently?
6. Are `GAP`, `Concat`, `FC`, and `Softmax` proportioned like visual anchors rather than main blocks?
7. Are arrows connected to centered anchors?
8. Are branch and backpropagation lines using the intended orthogonal or elbow route?
9. Is the condition branch clearly secondary?
10. Does the overall whitespace match the reference rhythm instead of looking evenly spaced?

If the answer is no for any of these, revise the spec before delivering the `.drawio`.

## Existing File Workflow

When editing an existing `.drawio` file:

1. Inspect the file:
   `python scripts/drawio_xml_tool.py inspect existing.drawio`
2. If needed, convert compressed pages to editable XML:
   `python scripts/drawio_xml_tool.py rewrite existing.drawio --output working.drawio --format uncompressed`
3. Write or update the target layout spec for the area being changed.
4. Patch the XML with the smallest possible diff that moves the file toward the target spec.
5. Run `validate` before returning the file.

Preserve page IDs, existing cell IDs, page settings, and unrelated local styles unless the request explicitly requires changes.

## Output Requirements

Return:

- the updated `.drawio` file
- a short change summary listing pages touched, layout-spec decisions, cells added or edited or removed, and whether the final file is compressed or uncompressed

## References

- Read `references/layout-spec.md` for the normalized spec contract and failure modes.
- Read `references/paper-architecture-example.json` for a paper-style CNN example.
- Read `references/xml-structure.md` only after the layout spec is stable or when patching existing XML.
