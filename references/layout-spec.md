# Layout spec for paper-style diagrams

## Purpose

Use a normalized layout spec to separate:

- layout recovery
- visual-token decisions
- draw.io XML generation

Do not jump straight from a screenshot to raw XML coordinates.

## Required top-level fields

```json
{
  "diagram_id": "paper-architecture-example",
  "diagram_name": "Paper Architecture Example",
  "canvas": {"w": 2600, "h": 1300},
  "style_tokens": {
    "font_title": 34,
    "font_title_family": "Arial",
    "font_body": 21,
    "font_body_family": "Arial",
    "font_caption": 18,
    "font_caption_family": "Arial",
    "font_formula": 26,
    "font_formula_family": "Times New Roman",
    "stroke": 3,
    "stack_dx": 26,
    "stack_dy": -25,
    "arrow_width": 3,
    "palette": "cool_gray_blue",
    "default_connector_route": "straight"
  },
  "nodes": [],
  "connectors": [],
  "constraints": []
}
```

## Node kinds

Use only this fixed vocabulary unless the task clearly requires an extension:

- `stack_block`: main convolution or feature stacks
- `small_stack`: compact stack for nodes such as GAP or Concat
- `flat_box`: secondary flat or low-profile branch block
- `vertical_bar`: FC or Softmax style bar

Each node must provide:

- `id`
- `kind`
- `x`
- `y`
- `w`
- `h`

Recommended fields:

- `layers`
- `lane`: `main` or `auxiliary`
- `role`: `primary`, `secondary`, or `anchor`
- `title`
- `body`
- `caption`
- `formula`

Example node:

```json
{
  "id": "conv2",
  "kind": "stack_block",
  "lane": "main",
  "role": "primary",
  "x": 835,
  "y": 415,
  "w": 100,
  "h": 300,
  "layers": 6,
  "title": {"text": "Conv2", "anchor": "top", "gap": 180, "box_w": 200},
  "body": {"text": "64 filters, kernel=5,\nBN + ReLU + MaxPool", "anchor": "top", "gap": 102, "box_w": 390}
}
```

## Text anchors

Use node-local text anchors instead of free-floating text whenever possible.

Allowed anchors:

- `top`
- `bottom`
- `left`
- `right`
- `center`

Title rules:

- always use the shared title font tier
- center on the owning node's visual bbox
- keep title gap stable across equivalent modules

Body rules:

- always use the shared body font tier
- keep body text visually attached to the owning node
- do not let body text define module width

Additional text fields:

- `tier`: `title`, `body`, `caption`, or `formula`
- `font_family`: optional override when the reference truly uses a different family
- `font_style`: draw.io numeric font-style mask
- `math`: set to `true` for LaTeX-like formulas or notation-heavy labels
- `align`: `left`, `center`, or `right`
- `line_height`: optional line-height multiplier for dense captions

Formula rules:

- prefer dedicated `formula` text blocks or `math: true` labels instead of flattening notation into plain text
- preserve LaTeX-style symbols such as `\mu_s`, `\sigma_t`, `\mathcal{E}`, `\frac{...}{...}`
- when formulas are present, render with diagrams.net math typesetting instead of fake ASCII approximations

Example formula block:

```json
{
  "formula": {
    "text": "\\mathcal{E}\\left(\\frac{x_i^s}{x_i^t}, y_i^s; N_s\\right)",
    "anchor": "center",
    "math": true,
    "tier": "formula",
    "box_w": 220
  }
}
```

## Connector rules

Each connector should use:

- `id`
- `source`
- `target`

Optional fields:

- `source_anchor`
- `target_anchor`
- `route`: `straight`, `orthogonal`, or `elbow`
- `orthogonal`: optional boolean shortcut for `route="orthogonal"`
- `elbow`: `horizontal` or `vertical`
- `dashed`
- `stroke_color`
- `waypoints`

Default anchors:

- main horizontal flow: `right` to `left`
- condition branch: `top` to `bottom`

Routing rules:

- main horizontal feature flow should stay straight unless the reference clearly bends it
- branch or feedback lines should usually be `orthogonal` or `elbow`, not freeform diagonals
- if a connector uses waypoints, the route should be intentional and explicit in the spec

## Style tokens

Use shared tokens for the whole figure:

- `font_title`
- `font_title_family`
- `font_body`
- `font_body_family`
- `font_caption`
- `font_caption_family`
- `font_formula`
- `font_formula_family`
- `stroke`
- `stack_dx`
- `stack_dy`
- `arrow_width`
- `palette`
- `centerline_tolerance`
- `default_connector_route`

These are global. Do not override them per stacked node unless the figure genuinely uses multiple visual systems.

## Relative constraints

Write important relationships explicitly in `constraints`. Use short plain-English rules, for example:

- `main flow follows one centerline from input to softmax`
- `gap is smaller than conv3`
- `fc is taller and thinner than softmax`
- `condition branch stays visually secondary`

Treat these as hard intent, not comments.

## Common failure modes

- Spreading modules evenly across the canvas instead of matching the reference rhythm
- Mixing different perspective offsets for different stacks
- Letting text width dictate module width
- Making GAP, Concat, or Softmax as visually heavy as the main stacks
- Dropping the condition branch too low or making it too large
- Connecting arrows to corners instead of visual centers
- Using one generic font family for every text role
- Flattening formulas into plain text instead of math-aware labels
- Letting branch connectors bend arbitrarily because route intent is implicit
- Preserving semantics while losing the reference layout

## Review checklist

Run `python scripts/drawio_xml_tool.py lint-layout spec.json` and check:

- main centerline spread
- node kind consistency
- title and body font consistency
- caption and formula font consistency
- secondary-branch size ratio
- FC and Softmax prominence ratio
- formula-like text without math rendering
- accidental bends in main-flow connectors

If warnings show up on core layout rules, revise the spec before rendering.
