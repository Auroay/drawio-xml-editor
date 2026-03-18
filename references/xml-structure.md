# diagrams.net XML structure

## Start here only after layout is stable

For reference-image recreation, do not start from raw XML. Start from `references/layout-spec.md`, lint the spec, then render XML from that spec. Use this file when you need to patch or inspect the generated XML structure.

## Minimal editable skeleton

```xml
<?xml version="1.0" encoding="utf-8"?>
<mxfile host="app.diagrams.net" modified="2026-03-16T00:00:00Z" agent="Codex" version="22.1.3" type="device">
  <diagram id="page-1" name="Page-1">
    <mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1200" pageHeight="800" math="0" shadow="0">
      <root>
        <mxCell id="0" />
        <mxCell id="1" parent="0" />
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
```

## Common editable patterns

### Rectangle vertex

```xml
<mxCell id="2" value="API Server" style="rounded=1;whiteSpace=wrap;html=1;align=center;verticalAlign=middle;" vertex="1" parent="1">
  <mxGeometry x="240" y="160" width="180" height="60" as="geometry" />
</mxCell>
```

### Decision diamond

```xml
<mxCell id="3" value="Valid?" style="rhombus;whiteSpace=wrap;html=1;align=center;verticalAlign=middle;" vertex="1" parent="1">
  <mxGeometry x="500" y="150" width="120" height="90" as="geometry" />
</mxCell>
```

### Orthogonal edge

```xml
<mxCell id="4" style="edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;endArrow=block;" edge="1" parent="1" source="2" target="3">
  <mxGeometry relative="1" as="geometry" />
</mxCell>
```

### Math-aware text

```xml
<mxCell id="5" value="$$\\mu_s, \\sigma_s$$" style="text;html=1;strokeColor=none;fillColor=none;align=center;verticalAlign=middle;fontFamily=Times New Roman;fontSize=26;fontColor=#111111;whiteSpace=wrap;math=1;" vertex="1" parent="1">
  <mxGeometry x="780" y="210" width="120" height="40" as="geometry" />
</mxCell>
```

Use `math="1"` on the page model when formulas are present. Prefer LaTeX-compatible labels for notation-heavy cells instead of ASCII approximations.

## Invariants to preserve

- Keep `mxCell id="0"` and `mxCell id="1" parent="0"` in every page root.
- Every `parent`, `source`, and `target` must point to an existing cell ID.
- Every vertex and edge should include `mxGeometry`.
- Keep labels in `value`. Use `&#10;` for visible line breaks.
- Keep font families and text tiers stable across equivalent annotations.
- Prefer explicit edge styles (`edgeStyle=none`, `orthogonalEdgeStyle`, or `elbowEdgeStyle`) over implicit routing.
- Reuse nearby style strings when patching an existing file. That keeps the visual language consistent.

## Compressed `.drawio` pages

Some `.drawio` files store the page body as compressed text inside `<diagram>`. Do not edit that payload by hand. Use `scripts/drawio_xml_tool.py rewrite ... --format uncompressed`, edit the expanded XML, then rewrite to compressed output if needed.
