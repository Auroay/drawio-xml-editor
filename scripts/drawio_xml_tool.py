#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import copy
import json
import re
import sys
import zlib
from pathlib import Path
from urllib.parse import quote, unquote
import xml.etree.ElementTree as ET


PALETTES = {
    "cool_gray_blue": {
        "fills": ["#8c9daf", "#a9b8c6", "#cad6e0", "#edf3f8"],
        "gradients": ["#6f8296", "#8598aa", "#a4b4c3", "#c7d5e0"],
        "stroke": "#425368",
        "text": "#111111",
    }
}

VALID_NODE_KINDS = {"stack_block", "small_stack", "flat_box", "vertical_bar"}
VALID_TEXT_ANCHORS = {"top", "bottom", "left", "right", "center"}
VALID_TEXT_TIERS = {"title", "body", "caption", "formula"}
VALID_TEXT_ALIGN = {"left", "center", "right"}
VALID_LANES = {"main", "auxiliary"}
VALID_ROLES = {"primary", "secondary", "anchor"}
VALID_EDGE_ROUTES = {"straight", "orthogonal", "elbow"}
TEXT_FIELD_ORDER = ("title", "body", "caption", "formula")
TEXT_TIER_BY_LABEL = {
    "title": "title",
    "body": "body",
    "caption": "caption",
    "formula": "formula",
}
FORMULA_HINT_PATTERN = re.compile(r"(\\[A-Za-z]+)|[_^{}]|(\\frac)|(\\mathcal)")
ASCII_GREEK_PATTERN = re.compile(r"(?<!\\)\b(mu|sigma|lambda|alpha|beta|gamma|theta|delta)_[A-Za-z0-9]")
ANCHOR_COORDS = {
    "left": (0, 0.5),
    "right": (1, 0.5),
    "top": (0.5, 0),
    "bottom": (0.5, 1),
    "center": (0.5, 0.5),
}
KIND_DEFAULTS = {
    "stack_block": {"layers": 3, "offset_scale": 1.0, "perspective_size": 22},
    "small_stack": {"layers": 2, "offset_scale": 0.65, "perspective_size": 18},
    "flat_box": {"layers": 1, "offset_scale": 0.0, "perspective_size": 18},
    "vertical_bar": {"layers": 1, "offset_scale": 0.0, "perspective_size": 18},
}
TEXT_TIER_DEFAULTS = {
    "title": {"font_size_token": "font_title", "font_family_token": "font_title_family", "gap_token": "title_gap", "default_gap": 140, "default_width_factor": 1.8, "default_width_floor": 180, "bold": True},
    "body": {"font_size_token": "font_body", "font_family_token": "font_body_family", "gap_token": "body_gap", "default_gap": 80, "default_width_factor": 2.2, "default_width_floor": 240, "bold": False},
    "caption": {"font_size_token": "font_caption", "font_family_token": "font_caption_family", "gap_token": "caption_gap", "default_gap": 52, "default_width_factor": 2.4, "default_width_floor": 220, "bold": False},
    "formula": {"font_size_token": "font_formula", "font_family_token": "font_formula_family", "gap_token": "formula_gap", "default_gap": 52, "default_width_factor": 2.6, "default_width_floor": 260, "bold": False},
}


class CellIdAllocator:
    def __init__(self, start: int = 2) -> None:
        self.current = start

    def next(self) -> str:
        value = str(self.current)
        self.current += 1
        return value


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def first_child(elem: ET.Element, name: str) -> ET.Element | None:
    for child in elem:
        if local_name(child.tag) == name:
            return child
    return None


def first_descendant(elem: ET.Element, name: str) -> ET.Element | None:
    for child in elem.iter():
        if local_name(child.tag) == name:
            return child
    return None


def deep_copy(elem: ET.Element) -> ET.Element:
    return copy.deepcopy(elem)


def parse_xml(path: Path) -> ET.Element:
    try:
        return ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ValueError(f"Failed to parse XML: {exc}") from exc


def diagram_elements(root: ET.Element) -> list[ET.Element]:
    if local_name(root.tag) != "mxfile":
        return []
    diagrams = [child for child in root if local_name(child.tag) == "diagram"]
    if not diagrams:
        raise ValueError("mxfile does not contain any <diagram> elements")
    return diagrams


def is_compressed_diagram(diagram: ET.Element) -> bool:
    return first_child(diagram, "mxGraphModel") is None and bool((diagram.text or "").strip())


def decode_payload(payload: str) -> ET.Element:
    raw_text = (payload or "").strip()
    if not raw_text:
        raise ValueError("Diagram payload is empty")

    if raw_text.startswith("<"):
        return ET.fromstring(raw_text)

    try:
        binary = base64.b64decode(raw_text)
    except Exception as exc:
        raise ValueError("Diagram payload is not valid base64") from exc

    last_error: Exception | None = None
    for wbits in (-15, 15, 31):
        try:
            inflated = zlib.decompress(binary, wbits)
            decoded = inflated.decode("utf-8")
            xml_text = decoded if decoded.lstrip().startswith("<") else unquote(decoded)
            return ET.fromstring(xml_text)
        except Exception as exc:
            last_error = exc

    raise ValueError(f"Failed to decode compressed diagram payload: {last_error}")


def encode_payload(graph_model: ET.Element) -> str:
    xml_text = ET.tostring(graph_model, encoding="utf-8", short_empty_elements=False).decode("utf-8")
    uri_encoded = quote(xml_text, safe="~()*!.'")
    compressor = zlib.compressobj(level=9, wbits=-15)
    compressed = compressor.compress(uri_encoded.encode("utf-8")) + compressor.flush()
    return base64.b64encode(compressed).decode("ascii")


def extract_graph_model(diagram: ET.Element) -> ET.Element:
    graph_model = first_child(diagram, "mxGraphModel")
    if graph_model is not None:
        return deep_copy(graph_model)
    return decode_payload(diagram.text or "")


def direct_cell_item(root_node: ET.Element) -> list[tuple[ET.Element, ET.Element]]:
    items: list[tuple[ET.Element, ET.Element]] = []
    for child in root_node:
        if local_name(child.tag) == "mxCell":
            items.append((child, child))
            continue

        cell = first_descendant(child, "mxCell")
        if cell is not None:
            items.append((child, cell))
    return items


def effective_id(wrapper: ET.Element, cell: ET.Element) -> str | None:
    return cell.get("id") or wrapper.get("id")


def geometry_child(cell: ET.Element) -> ET.Element | None:
    return first_child(cell, "mxGeometry")


def inspect_graph_model(graph_model: ET.Element) -> dict:
    root_node = first_child(graph_model, "root")
    if root_node is None:
        raise ValueError("mxGraphModel is missing a <root> node")

    items = direct_cell_item(root_node)
    ids: list[str] = []
    vertex_count = 0
    edge_count = 0
    missing_geometry = 0

    for wrapper, cell in items:
        cell_id = effective_id(wrapper, cell)
        if cell_id:
            ids.append(cell_id)

        if cell.get("vertex") == "1":
            vertex_count += 1
            if geometry_child(cell) is None:
                missing_geometry += 1

        if cell.get("edge") == "1":
            edge_count += 1
            if geometry_child(cell) is None:
                missing_geometry += 1

    numeric_ids = [int(value) for value in ids if value.isdigit()]
    return {
        "cell_count": len(items),
        "vertex_count": vertex_count,
        "edge_count": edge_count,
        "max_numeric_id": max(numeric_ids) if numeric_ids else None,
        "has_root_cells": "0" in ids and "1" in ids,
        "missing_geometry_count": missing_geometry,
    }


def inspect_document(root: ET.Element) -> dict:
    root_tag = local_name(root.tag)
    summary = {"root_tag": root_tag}

    if root_tag == "mxfile":
        diagrams = []
        for diagram in diagram_elements(root):
            compressed = is_compressed_diagram(diagram)
            graph_model = extract_graph_model(diagram)
            item = inspect_graph_model(graph_model)
            item.update(
                {
                    "id": diagram.get("id"),
                    "name": diagram.get("name"),
                    "compressed": compressed,
                }
            )
            diagrams.append(item)

        summary["diagram_count"] = len(diagrams)
        summary["diagrams"] = diagrams
        return summary

    if root_tag == "mxGraphModel":
        summary["diagram_count"] = 1
        summary["diagrams"] = [inspect_graph_model(root)]
        return summary

    raise ValueError(f"Unsupported root tag: {root_tag}")


def validate_graph_model(graph_model: ET.Element) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    root_node = first_child(graph_model, "root")
    if root_node is None:
        return ["mxGraphModel is missing a <root> node"], warnings

    cells_by_id: dict[str, ET.Element] = {}
    duplicates: list[str] = []

    for wrapper, cell in direct_cell_item(root_node):
        cell_id = effective_id(wrapper, cell)
        if not cell_id:
            warnings.append("Found a root child without a cell id")
            continue

        if cell_id in cells_by_id:
            duplicates.append(cell_id)
        cells_by_id[cell_id] = cell

    if duplicates:
        errors.append(f"Duplicate cell ids: {sorted(set(duplicates))}")

    if "0" not in cells_by_id:
        errors.append("Missing root cell id=0")
    if "1" not in cells_by_id:
        errors.append("Missing root cell id=1")
    elif cells_by_id["1"].get("parent") != "0":
        errors.append('Cell id=1 must have parent="0"')

    for cell_id, cell in cells_by_id.items():
        parent = cell.get("parent")
        if cell_id != "0" and parent and parent not in cells_by_id:
            errors.append(f'Cell {cell_id} references missing parent "{parent}"')

        if cell.get("vertex") == "1" or cell.get("edge") == "1":
            if geometry_child(cell) is None:
                errors.append(f"Cell {cell_id} is missing mxGeometry")

        if cell.get("edge") == "1":
            source = cell.get("source")
            target = cell.get("target")
            if source and source not in cells_by_id:
                errors.append(f'Edge {cell_id} references missing source "{source}"')
            if target and target not in cells_by_id:
                errors.append(f'Edge {cell_id} references missing target "{target}"')

    return errors, warnings


def validate_document(root: ET.Element) -> dict:
    report = inspect_document(root)
    diagram_reports = []
    all_errors: list[str] = []
    all_warnings: list[str] = []

    if local_name(root.tag) == "mxfile":
        diagrams = diagram_elements(root)
        for index, diagram in enumerate(diagrams):
            errors, warnings = validate_graph_model(extract_graph_model(diagram))
            diagram_reports.append(
                {
                    "index": index,
                    "id": diagram.get("id"),
                    "name": diagram.get("name"),
                    "errors": errors,
                    "warnings": warnings,
                }
            )
            all_errors.extend(f"[diagram {index}] {message}" for message in errors)
            all_warnings.extend(f"[diagram {index}] {message}" for message in warnings)
    else:
        errors, warnings = validate_graph_model(root)
        diagram_reports.append({"index": 0, "errors": errors, "warnings": warnings})
        all_errors.extend(errors)
        all_warnings.extend(warnings)

    report["valid"] = not all_errors
    report["errors"] = all_errors
    report["warnings"] = all_warnings
    report["diagram_reports"] = diagram_reports
    return report


def rewrite_document(root: ET.Element, output_format: str) -> ET.Element:
    root_tag = local_name(root.tag)
    if root_tag == "mxGraphModel":
        if output_format == "compressed":
            raise ValueError("Cannot write a standalone mxGraphModel as compressed .drawio without an mxfile wrapper")
        return deep_copy(root)

    if root_tag != "mxfile":
        raise ValueError(f"Unsupported root tag: {root_tag}")

    new_root = deep_copy(root)
    for diagram in diagram_elements(new_root):
        existing_graph = first_child(diagram, "mxGraphModel")

        if output_format == "uncompressed":
            if existing_graph is None:
                graph_model = decode_payload(diagram.text or "")
                diagram.text = None
                for child in list(diagram):
                    diagram.remove(child)
                diagram.append(graph_model)
            continue

        graph_model = deep_copy(existing_graph) if existing_graph is not None else decode_payload(diagram.text or "")
        payload = encode_payload(graph_model)
        for child in list(diagram):
            diagram.remove(child)
        diagram.text = payload

    return new_root


def write_xml(root: ET.Element, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(root)
    try:
        ET.indent(tree, space="  ")
    except AttributeError:
        pass
    tree.write(output_path, encoding="utf-8", xml_declaration=True, short_empty_elements=False)


def print_json(data: dict) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Failed to parse JSON: {exc}") from exc


def as_number(value: object, name: str, errors: list[str], *, minimum: float | None = None) -> float | None:
    if isinstance(value, (int, float)):
        number = float(value)
        if minimum is not None and number < minimum:
            errors.append(f"{name} must be >= {minimum}")
            return None
        return number
    errors.append(f"{name} must be a number")
    return None


def as_bool(value: object, name: str, errors: list[str]) -> bool | None:
    if isinstance(value, bool):
        return value
    errors.append(f"{name} must be a boolean")
    return None


def validate_string_token(value: object, name: str, errors: list[str]) -> None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{name} must be a non-empty string")


def resolve_palette(value: object, errors: list[str]) -> dict | None:
    if isinstance(value, str):
        palette = PALETTES.get(value)
        if palette is None:
            errors.append(f'Unknown palette "{value}"')
            return None
        return palette

    if isinstance(value, dict):
        fills = value.get("fills")
        gradients = value.get("gradients", fills)
        stroke = value.get("stroke")
        text = value.get("text", "#111111")
        if not isinstance(fills, list) or len(fills) < 2:
            errors.append("palette.fills must be a list with at least 2 colors")
            return None
        if not isinstance(gradients, list) or len(gradients) < 2:
            errors.append("palette.gradients must be a list with at least 2 colors")
            return None
        if not isinstance(stroke, str):
            errors.append("palette.stroke must be a string color")
            return None
        if not isinstance(text, str):
            errors.append("palette.text must be a string color")
            return None
        return {"fills": fills, "gradients": gradients, "stroke": stroke, "text": text}

    errors.append("style_tokens.palette must be a palette name or object")
    return None


def default_text_tier(label: str) -> str:
    return TEXT_TIER_BY_LABEL.get(label, "body")


def normalize_text_tier(value: object, fallback: str) -> str:
    return value if isinstance(value, str) and value in VALID_TEXT_TIERS else fallback


def text_tier_defaults(tier: str) -> dict:
    return TEXT_TIER_DEFAULTS[normalize_text_tier(tier, "body")]


def resolve_font_size(style_tokens: dict, text_spec: dict, fallback_tier: str) -> float:
    tier = normalize_text_tier(text_spec.get("tier"), fallback_tier)
    defaults = text_tier_defaults(tier)
    return float(text_spec.get("font_size", style_tokens.get(defaults["font_size_token"], style_tokens["font_body"])))


def resolve_font_family(style_tokens: dict, text_spec: dict, fallback_tier: str) -> str:
    tier = normalize_text_tier(text_spec.get("tier"), fallback_tier)
    defaults = text_tier_defaults(tier)
    family = text_spec.get("font_family", style_tokens.get(defaults["font_family_token"]))
    if isinstance(family, str) and family.strip():
        return family
    return "Helvetica"


def resolve_font_style(text_spec: dict, *, bold_default: bool) -> int:
    if isinstance(text_spec.get("font_style"), int):
        return int(text_spec["font_style"])
    return 1 if bold_default else 0


def looks_like_formula(text: str) -> bool:
    if "$$" in text or "\\(" in text or "\\[" in text:
        return True
    return bool(FORMULA_HINT_PATTERN.search(text))


def uses_ascii_greek_names(text: str) -> bool:
    return bool(ASCII_GREEK_PATTERN.search(text))


def text_uses_math(text_spec: dict) -> bool:
    if not isinstance(text_spec, dict):
        return False
    if text_spec.get("math") is True:
        return True
    text = text_spec.get("text")
    return isinstance(text, str) and looks_like_formula(text)


def diagram_uses_math(spec: dict) -> bool:
    for node in spec.get("nodes", []):
        if not isinstance(node, dict):
            continue
        for label in TEXT_FIELD_ORDER:
            if text_uses_math(node.get(label)):
                return True
    return False


def normalize_connector_route(connector: dict, style_tokens: dict) -> str:
    route = connector.get("route")
    if isinstance(route, str) and route in VALID_EDGE_ROUTES:
        return route
    if connector.get("orthogonal") is True:
        return "orthogonal"
    default_route = style_tokens.get("default_connector_route", "straight")
    if isinstance(default_route, str) and default_route in VALID_EDGE_ROUTES:
        return default_route
    return "straight"


def node_layer_count(node: dict) -> int:
    default_layers = KIND_DEFAULTS[node["kind"]]["layers"]
    value = node.get("layers", default_layers)
    return int(value)


def node_offset_scale(node: dict) -> float:
    return float(KIND_DEFAULTS[node["kind"]]["offset_scale"])


def node_visual_bbox(node: dict, style_tokens: dict) -> dict:
    layers = node_layer_count(node)
    dx = float(style_tokens["stack_dx"]) * node_offset_scale(node)
    dy = float(style_tokens["stack_dy"]) * node_offset_scale(node)
    if layers <= 1:
        return {"x": float(node["x"]), "y": float(node["y"]), "w": float(node["w"]), "h": float(node["h"])}

    x = float(node["x"])
    y = float(node["y"])
    w = float(node["w"])
    h = float(node["h"])
    dx_total = dx * (layers - 1)
    dy_total = dy * (layers - 1)
    min_x = min(x, x + dx_total)
    min_y = min(y, y + dy_total)
    max_x = max(x + w, x + w + dx_total)
    max_y = max(y + h, y + h + dy_total)
    return {"x": min_x, "y": min_y, "w": max_x - min_x, "h": max_y - min_y}


def validate_text_spec(spec: object, node_id: str, label: str, style_tokens: dict, warnings: list[str], errors: list[str]) -> None:
    if spec is None:
        return
    if not isinstance(spec, dict):
        errors.append(f"{node_id}.{label} must be an object")
        return
    if not isinstance(spec.get("text"), str) or not spec["text"].strip():
        errors.append(f"{node_id}.{label}.text must be a non-empty string")
    anchor = spec.get("anchor", "top")
    if anchor not in VALID_TEXT_ANCHORS:
        errors.append(f'{node_id}.{label}.anchor must be one of {sorted(VALID_TEXT_ANCHORS)}')

    tier = spec.get("tier")
    if tier is not None and tier not in VALID_TEXT_TIERS:
        errors.append(f'{node_id}.{label}.tier must be one of {sorted(VALID_TEXT_TIERS)}')

    gap = spec.get("gap")
    if gap is not None:
        as_number(gap, f"{node_id}.{label}.gap", errors, minimum=0)

    font_size = spec.get("font_size")
    if font_size is not None:
        defaults = text_tier_defaults(normalize_text_tier(spec.get("tier"), default_text_tier(label)))
        default = style_tokens.get(defaults["font_size_token"], style_tokens.get("font_body", 0))
        size = as_number(font_size, f"{node_id}.{label}.font_size", errors, minimum=1)
        if size is not None and size != float(default):
            warnings.append(f"{node_id}.{label}.font_size overrides the shared {label} tier")

    font_family = spec.get("font_family")
    if font_family is not None and (not isinstance(font_family, str) or not font_family.strip()):
        errors.append(f"{node_id}.{label}.font_family must be a non-empty string")

    font_style = spec.get("font_style")
    if font_style is not None:
        as_number(font_style, f"{node_id}.{label}.font_style", errors, minimum=0)

    align = spec.get("align")
    if align is not None and align not in VALID_TEXT_ALIGN:
        errors.append(f'{node_id}.{label}.align must be one of {sorted(VALID_TEXT_ALIGN)}')

    line_height = spec.get("line_height")
    if line_height is not None:
        as_number(line_height, f"{node_id}.{label}.line_height", errors, minimum=0.5)

    math_flag = spec.get("math")
    if math_flag is not None:
        as_bool(math_flag, f"{node_id}.{label}.math", errors)

    text = spec.get("text")
    if isinstance(text, str) and looks_like_formula(text) and math_flag is not True:
        warnings.append(f"{node_id}.{label} looks formula-like; consider setting math=true")
    if isinstance(text, str) and uses_ascii_greek_names(text):
        warnings.append(f"{node_id}.{label} uses ASCII greek names; prefer LaTeX commands such as \\mu_s or \\sigma_t")


def lint_layout_spec(spec: dict) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    metrics: dict = {}

    if not isinstance(spec, dict):
        return {
            "valid": False,
            "review_passed": False,
            "errors": ["Layout spec root must be a JSON object"],
            "warnings": [],
            "metrics": {},
        }

    canvas = spec.get("canvas")
    if not isinstance(canvas, dict):
        errors.append("canvas must be an object")
        canvas = {}

    canvas_w = as_number(canvas.get("w"), "canvas.w", errors, minimum=1) if isinstance(canvas, dict) else None
    canvas_h = as_number(canvas.get("h"), "canvas.h", errors, minimum=1) if isinstance(canvas, dict) else None

    style_tokens = spec.get("style_tokens")
    if not isinstance(style_tokens, dict):
        errors.append("style_tokens must be an object")
        style_tokens = {}

    required_token_fields = ["font_title", "font_body", "stroke", "stack_dx", "stack_dy", "arrow_width", "palette"]
    for field in required_token_fields:
        if field not in style_tokens:
            errors.append(f"style_tokens.{field} is required")

    for field in ("font_title", "font_body", "font_caption", "font_formula", "stroke", "arrow_width"):
        if field in style_tokens:
            as_number(style_tokens[field], f"style_tokens.{field}", errors, minimum=1)

    for field in ("stack_dx", "stack_dy"):
        if field in style_tokens:
            as_number(style_tokens[field], f"style_tokens.{field}", errors)

    for field in ("font_title_family", "font_body_family", "font_caption_family", "font_formula_family", "default_connector_route"):
        if field in style_tokens:
            validate_string_token(style_tokens[field], f"style_tokens.{field}", errors)

    if "default_connector_route" in style_tokens and style_tokens["default_connector_route"] not in VALID_EDGE_ROUTES:
        errors.append(f'style_tokens.default_connector_route must be one of {sorted(VALID_EDGE_ROUTES)}')

    if "palette" in style_tokens:
        resolve_palette(style_tokens["palette"], errors)

    nodes = spec.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty array")
        nodes = []

    connectors = spec.get("connectors", [])
    if not isinstance(connectors, list):
        errors.append("connectors must be an array")
        connectors = []

    constraints = spec.get("constraints", [])
    if not isinstance(constraints, list):
        errors.append("constraints must be an array")
        constraints = []
    elif not constraints:
        warnings.append("constraints is empty; relative layout intent is not explicit")

    node_ids: dict[str, dict] = {}
    main_nodes: list[dict] = []
    auxiliary_nodes: list[dict] = []
    primary_nodes: list[dict] = []

    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"nodes[{index}] must be an object")
            continue

        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id.strip():
            errors.append(f"nodes[{index}].id must be a non-empty string")
            continue

        if node_id in node_ids:
            errors.append(f'Duplicate node id "{node_id}"')
            continue
        node_ids[node_id] = node

        kind = node.get("kind")
        if kind not in VALID_NODE_KINDS:
            errors.append(f'{node_id}.kind must be one of {sorted(VALID_NODE_KINDS)}')
            continue

        for field in ("x", "y", "w", "h"):
            as_number(node.get(field), f"{node_id}.{field}", errors, minimum=0 if field in ("x", "y") else 1)

        layers = node.get("layers", KIND_DEFAULTS[kind]["layers"])
        if not isinstance(layers, int) or layers < 1:
            errors.append(f"{node_id}.layers must be a positive integer")

        if "stack_dx" in node or "stack_dy" in node:
            warnings.append(f"{node_id} defines node-level stack offsets; keep perspective global if possible")

        lane = node.get("lane", "main")
        if lane not in VALID_LANES:
            errors.append(f'{node_id}.lane must be one of {sorted(VALID_LANES)}')
        elif lane == "main":
            main_nodes.append(node)
        else:
            auxiliary_nodes.append(node)

        role = node.get("role", "primary")
        if role not in VALID_ROLES:
            errors.append(f'{node_id}.role must be one of {sorted(VALID_ROLES)}')
        elif role == "primary":
            primary_nodes.append(node)

        for label in TEXT_FIELD_ORDER:
            validate_text_spec(node.get(label), node_id, label, style_tokens, warnings, errors)

    connector_ids: set[str] = set()
    for index, connector in enumerate(connectors):
        if not isinstance(connector, dict):
            errors.append(f"connectors[{index}] must be an object")
            continue

        connector_id = connector.get("id")
        if not isinstance(connector_id, str) or not connector_id.strip():
            errors.append(f"connectors[{index}].id must be a non-empty string")
        elif connector_id in connector_ids:
            errors.append(f'Duplicate connector id "{connector_id}"')
        else:
            connector_ids.add(connector_id)

        kind = connector.get("kind", "connector_arrow")
        if kind != "connector_arrow":
            errors.append(f'Connector {connector_id or index} has unsupported kind "{kind}"')

        for endpoint in ("source", "target"):
            value = connector.get(endpoint)
            if not isinstance(value, str) or value not in node_ids:
                errors.append(f'Connector {connector_id or index} references unknown {endpoint} "{value}"')

        for anchor_field in ("source_anchor", "target_anchor"):
            anchor = connector.get(anchor_field)
            if anchor is not None and anchor not in VALID_TEXT_ANCHORS:
                errors.append(f'{connector_id or index}.{anchor_field} must be one of {sorted(VALID_TEXT_ANCHORS)}')

        route = connector.get("route")
        if route is not None and route not in VALID_EDGE_ROUTES:
            errors.append(f'{connector_id or index}.route must be one of {sorted(VALID_EDGE_ROUTES)}')

        orthogonal = connector.get("orthogonal")
        if orthogonal is not None:
            as_bool(orthogonal, f"{connector_id or index}.orthogonal", errors)

        dashed = connector.get("dashed")
        if dashed is not None:
            as_bool(dashed, f"{connector_id or index}.dashed", errors)

        elbow = connector.get("elbow")
        if elbow is not None and elbow not in {"horizontal", "vertical"}:
            errors.append(f'{connector_id or index}.elbow must be "horizontal" or "vertical"')

        stroke_color = connector.get("stroke_color")
        if stroke_color is not None and (not isinstance(stroke_color, str) or not stroke_color.strip()):
            errors.append(f"{connector_id or index}.stroke_color must be a non-empty string")

        waypoints = connector.get("waypoints")
        if waypoints is not None:
            if not isinstance(waypoints, list):
                errors.append(f"{connector_id or index}.waypoints must be an array")
            else:
                for point_index, point in enumerate(waypoints):
                    if not isinstance(point, dict):
                        errors.append(f"{connector_id or index}.waypoints[{point_index}] must be an object")
                        continue
                    as_number(point.get("x"), f"{connector_id or index}.waypoints[{point_index}].x", errors)
                    as_number(point.get("y"), f"{connector_id or index}.waypoints[{point_index}].y", errors)

        if route == "straight" and connector.get("waypoints"):
            warnings.append(f"{connector_id or index} declares route=straight but also provides waypoints")

    if not errors and canvas_h is not None and main_nodes:
        visual_centers = []
        for node in main_nodes:
            bbox = node_visual_bbox(node, style_tokens)
            visual_centers.append(bbox["y"] + bbox["h"] / 2)

        centerline_spread = max(visual_centers) - min(visual_centers)
        tolerance = float(style_tokens.get("centerline_tolerance", canvas_h * 0.12))
        metrics["main_centerline_spread"] = round(centerline_spread, 2)
        metrics["centerline_tolerance"] = round(tolerance, 2)
        if centerline_spread > tolerance:
            warnings.append("Main-flow centerline drift is larger than the configured tolerance")

        ordered_main = sorted(main_nodes, key=lambda item: float(item["x"]))
        horizontal_gaps = []
        previous_bbox = None
        for node in ordered_main:
            bbox = node_visual_bbox(node, style_tokens)
            if previous_bbox is not None:
                horizontal_gaps.append(round(bbox["x"] - (previous_bbox["x"] + previous_bbox["w"]), 2))
            previous_bbox = bbox
        metrics["main_horizontal_gaps"] = horizontal_gaps
        if any(gap < 0 for gap in horizontal_gaps):
            warnings.append("Main-flow nodes overlap horizontally")

    if not errors:
        primary_areas = [float(node["w"]) * float(node["h"]) for node in primary_nodes if node.get("lane", "main") == "main"]
        reference_primary_area = max(primary_areas) if primary_areas else None

        if reference_primary_area is not None:
            auxiliary_ratios = {}
            for node in auxiliary_nodes:
                ratio = (float(node["w"]) * float(node["h"])) / reference_primary_area
                auxiliary_ratios[node["id"]] = round(ratio, 3)
                if ratio > 0.6:
                    warnings.append(f'{node["id"]} is too large for a secondary branch block')
            if auxiliary_ratios:
                metrics["auxiliary_area_ratios"] = auxiliary_ratios

            conv3 = node_ids.get("conv3")
            if conv3 is not None:
                conv3_area = float(conv3["w"]) * float(conv3["h"])
                for small_name in ("gap", "concat"):
                    small_node = node_ids.get(small_name)
                    if small_node is not None:
                        ratio = (float(small_node["w"]) * float(small_node["h"])) / conv3_area
                        metrics[f"{small_name}_to_conv3_area_ratio"] = round(ratio, 3)
                        if ratio > 0.4:
                            warnings.append(f"{small_name} is too visually heavy relative to conv3")

                condition_branch = node_ids.get("condition_branch")
                if condition_branch is not None:
                    ratio = (float(condition_branch["w"]) * float(condition_branch["h"])) / conv3_area
                    metrics["condition_branch_to_conv3_area_ratio"] = round(ratio, 3)
                    if ratio > 0.6:
                        warnings.append("condition_branch exceeds the recommended prominence relative to conv3")

            fc = node_ids.get("fc")
            softmax = node_ids.get("softmax")
            if fc is not None and softmax is not None:
                width_ratio = float(softmax["w"]) / float(fc["w"])
                height_ratio = float(softmax["h"]) / float(fc["h"])
                metrics["softmax_to_fc_width_ratio"] = round(width_ratio, 3)
                metrics["softmax_to_fc_height_ratio"] = round(height_ratio, 3)
                if width_ratio >= 1:
                    warnings.append("softmax should be narrower than fc")
                if not (0.7 <= height_ratio <= 0.85):
                    warnings.append("softmax height is outside the recommended ratio relative to fc")

        text_override_count = 0
        formula_text_count = 0
        for node in nodes:
            for label in TEXT_FIELD_ORDER:
                text_spec = node.get(label)
                if not isinstance(text_spec, dict):
                    continue
                tier = normalize_text_tier(text_spec.get("tier"), default_text_tier(label))
                defaults = text_tier_defaults(tier)
                default_family = style_tokens.get(defaults["font_family_token"])
                if default_family and text_spec.get("font_family") and text_spec.get("font_family") != default_family:
                    text_override_count += 1
                if text_uses_math(text_spec):
                    formula_text_count += 1
        metrics["formula_text_count"] = formula_text_count
        metrics["text_font_override_count"] = text_override_count
        if text_override_count > 2:
            warnings.append("Too many text blocks override the shared font families")

        main_connector_route_counts = {"straight": 0, "orthogonal": 0, "elbow": 0}
        for connector in connectors:
            if not isinstance(connector, dict):
                continue
            source = node_ids.get(connector.get("source"))
            target = node_ids.get(connector.get("target"))
            if source is None or target is None:
                continue
            if source.get("lane", "main") == "main" and target.get("lane", "main") == "main":
                route = normalize_connector_route(connector, style_tokens)
                main_connector_route_counts[route] += 1
                if connector.get("waypoints") and route == "straight":
                    warnings.append(f'{connector.get("id", "connector")} adds bends to a main-flow connection')
        metrics["main_connector_routes"] = main_connector_route_counts

    if "stack_dx" in style_tokens and "stack_dy" in style_tokens:
        if float(style_tokens["stack_dx"]) == 0 or float(style_tokens["stack_dy"]) == 0:
            warnings.append("stack_dx and stack_dy should both be non-zero for consistent perspective")

    return {
        "valid": not errors,
        "review_passed": not errors and not warnings,
        "errors": errors,
        "warnings": warnings,
        "metrics": metrics,
        "node_count": len(nodes),
        "connector_count": len(connectors),
    }


def estimate_text_box(text: str, font_size: float, default_width: float, line_height: float = 1.7) -> tuple[float, float]:
    lines = max(1, text.count("\n") + 1)
    effective_line_height = max(0.8, line_height)
    height = max(font_size * (effective_line_height * lines), font_size * effective_line_height)
    return default_width, height


def normalize_text_anchor(anchor: str | None) -> str:
    return anchor if anchor in VALID_TEXT_ANCHORS else "top"


def normalize_text_align(align: str | None) -> str:
    return align if align in VALID_TEXT_ALIGN else "center"


def build_text_geometry(node_bbox: dict, text_spec: dict, font_size: float, default_width: float, default_gap: float) -> dict:
    text = text_spec["text"]
    box_w = float(text_spec.get("box_w", default_width))
    line_height = float(text_spec.get("line_height", 1.7))
    _, auto_h = estimate_text_box(text, font_size, box_w, line_height)
    box_h = float(text_spec.get("box_h", auto_h))
    gap = float(text_spec.get("gap", default_gap))
    anchor = normalize_text_anchor(text_spec.get("anchor"))

    center_x = node_bbox["x"] + node_bbox["w"] / 2
    center_y = node_bbox["y"] + node_bbox["h"] / 2

    if anchor == "top":
        x = center_x - box_w / 2
        y = node_bbox["y"] - gap - box_h
    elif anchor == "bottom":
        x = center_x - box_w / 2
        y = node_bbox["y"] + node_bbox["h"] + gap
    elif anchor == "left":
        x = node_bbox["x"] - gap - box_w
        y = center_y - box_h / 2
    elif anchor == "right":
        x = node_bbox["x"] + node_bbox["w"] + gap
        y = center_y - box_h / 2
    else:
        x = center_x - box_w / 2
        y = center_y - box_h / 2

    return {"x": x, "y": y, "w": box_w, "h": box_h}


def shade_index(layer_index: int, layer_count: int, palette_length: int) -> int:
    if layer_count <= 1:
        return min(palette_length - 1, max(0, palette_length // 2))
    ratio = layer_index / max(1, layer_count - 1)
    return min(palette_length - 1, round(ratio * (palette_length - 1)))


def cube_style(palette: dict, stroke_width: float, size: float, layer_index: int, layer_count: int) -> str:
    fill_index = shade_index(layer_index, layer_count, len(palette["fills"]))
    fill = palette["fills"][fill_index]
    gradient = palette["gradients"][min(fill_index, len(palette["gradients"]) - 1)]
    return ";".join(
        [
            "shape=cube",
            f"size={int(size)}",
            "whiteSpace=wrap",
            "html=1",
            "boundedLbl=1",
            f"fillColor={fill}",
            f"gradientColor={gradient}",
            f"strokeColor={palette['stroke']}",
            f"strokeWidth={stroke_width}",
        ]
    )


def prepare_text_value(text_spec: dict) -> str:
    text = text_spec["text"]
    if text_uses_math(text_spec) and not any(token in text for token in ("$$", "\\(", "\\[")):
        return f"$${text}$$"
    return text


def text_style(
    font_size: float,
    text_color: str,
    font_family: str,
    *,
    font_style: int,
    align: str,
    math: bool,
) -> str:
    parts = [
        "text",
        "html=1",
        "strokeColor=none",
        "fillColor=none",
        f"align={normalize_text_align(align)}",
        "verticalAlign=middle",
        f"fontFamily={font_family}",
        f"fontSize={font_size}",
        f"fontColor={text_color}",
        "whiteSpace=wrap",
    ]
    if math:
        parts.append("math=1")
    if font_style:
        parts.append(f"fontStyle={font_style}")
    return ";".join(parts)


def edge_style(
    palette: dict,
    arrow_width: float,
    source_anchor: str,
    target_anchor: str,
    *,
    route: str,
    dashed: bool,
    stroke_color: str | None = None,
    elbow: str | None = None,
) -> str:
    exit_x, exit_y = ANCHOR_COORDS[source_anchor]
    entry_x, entry_y = ANCHOR_COORDS[target_anchor]
    parts = [
        "html=1",
        "rounded=0",
        f"strokeColor={stroke_color or palette['stroke']}",
        f"strokeWidth={arrow_width}",
        "endArrow=classic",
        "endFill=1",
        f"exitX={exit_x}",
        f"exitY={exit_y}",
        f"entryX={entry_x}",
        f"entryY={entry_y}",
    ]
    if dashed:
        parts.extend(["dashed=1", "dashPattern=8 8"])
    if route == "orthogonal":
        parts.extend(["edgeStyle=orthogonalEdgeStyle", "orthogonalLoop=1", "jettySize=auto"])
    elif route == "elbow":
        parts.extend(["edgeStyle=elbowEdgeStyle", "orthogonalLoop=1", "jettySize=auto"])
        if elbow in {"horizontal", "vertical"}:
            parts.append(f"elbow={elbow}")
    else:
        parts.append("edgeStyle=none")
    return ";".join(parts)


def add_vertex(root_node: ET.Element, cell_id: str, style: str, x: float, y: float, w: float, h: float, value: str = "") -> ET.Element:
    cell = ET.SubElement(
        root_node,
        "mxCell",
        {
            "id": cell_id,
            "value": value,
            "style": style,
            "vertex": "1",
            "parent": "1",
        },
    )
    ET.SubElement(
        cell,
        "mxGeometry",
        {
            "x": str(round(x, 2)),
            "y": str(round(y, 2)),
            "width": str(round(w, 2)),
            "height": str(round(h, 2)),
            "as": "geometry",
        },
    )
    return cell


def add_edge(
    root_node: ET.Element,
    cell_id: str,
    style: str,
    source_id: str,
    target_id: str,
    waypoints: list[dict] | None = None,
) -> ET.Element:
    cell = ET.SubElement(
        root_node,
        "mxCell",
        {
            "id": cell_id,
            "style": style,
            "edge": "1",
            "parent": "1",
            "source": source_id,
            "target": target_id,
        },
    )
    geometry = ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
    if waypoints:
        array = ET.SubElement(geometry, "Array", {"as": "points"})
        for point in waypoints:
            ET.SubElement(
                array,
                "mxPoint",
                {
                    "x": str(round(float(point["x"]), 2)),
                    "y": str(round(float(point["y"]), 2)),
                },
            )
    return cell


def add_text_cell(
    root_node: ET.Element,
    allocator: CellIdAllocator,
    palette: dict,
    style_tokens: dict,
    text_spec: dict,
    node_bbox: dict,
    *,
    fallback_tier: str,
    node_width: float,
) -> str:
    tier = normalize_text_tier(text_spec.get("tier"), fallback_tier)
    defaults = text_tier_defaults(tier)
    font_size = resolve_font_size(style_tokens, text_spec, fallback_tier)
    default_width = float(text_spec.get("box_w", max(node_width * defaults["default_width_factor"], defaults["default_width_floor"])))
    default_gap = float(style_tokens.get(defaults["gap_token"], defaults["default_gap"]))
    geometry = build_text_geometry(node_bbox, text_spec, font_size, default_width, default_gap)
    cell_id = allocator.next()
    font_style = resolve_font_style(text_spec, bold_default=bool(defaults["bold"]))
    add_vertex(
        root_node,
        cell_id,
        text_style(
            font_size,
            palette["text"],
            resolve_font_family(style_tokens, text_spec, fallback_tier),
            font_style=font_style,
            align=str(text_spec.get("align", "center")),
            math=text_uses_math(text_spec),
        ),
        geometry["x"],
        geometry["y"],
        geometry["w"],
        geometry["h"],
        value=prepare_text_value(text_spec),
    )
    return cell_id


def build_mxfile(spec: dict) -> tuple[ET.Element, ET.Element]:
    canvas = spec["canvas"]
    diagram_id = spec.get("diagram_id", "diagram-1")
    diagram_name = spec.get("diagram_name", "Page-1")

    mxfile = ET.Element(
        "mxfile",
        {
            "host": "app.diagrams.net",
            "modified": "2026-03-16T00:00:00Z",
            "agent": "Codex",
            "version": "22.1.3",
            "type": "device",
        },
    )
    diagram = ET.SubElement(mxfile, "diagram", {"id": diagram_id, "name": diagram_name})
    graph_model = ET.SubElement(
        diagram,
        "mxGraphModel",
        {
            "dx": str(int(canvas.get("w", 1200))),
            "dy": str(int(canvas.get("h", 800))),
            "grid": "0",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": str(int(canvas.get("page_width", canvas.get("w", 1200)))),
            "pageHeight": str(int(canvas.get("page_height", canvas.get("h", 800)))),
            "math": "1" if diagram_uses_math(spec) else "0",
            "shadow": "0",
        },
    )
    root_node = ET.SubElement(graph_model, "root")
    ET.SubElement(root_node, "mxCell", {"id": "0"})
    ET.SubElement(root_node, "mxCell", {"id": "1", "parent": "0"})
    return mxfile, root_node


def render_node(root_node: ET.Element, allocator: CellIdAllocator, node: dict, style_tokens: dict, palette: dict) -> dict:
    kind = node["kind"]
    default = KIND_DEFAULTS[kind]
    layers = node_layer_count(node)
    stroke_width = float(style_tokens["stroke"])
    base_x = float(node["x"])
    base_y = float(node["y"])
    width = float(node["w"])
    height = float(node["h"])
    dx = float(style_tokens["stack_dx"]) * node_offset_scale(node)
    dy = float(style_tokens["stack_dy"]) * node_offset_scale(node)
    size = float(default["perspective_size"])

    front_id = ""
    for depth in range(layers - 1, -1, -1):
        layer_order = (layers - 1) - depth
        layer_x = base_x + (dx * depth)
        layer_y = base_y + (dy * depth)
        cell_id = allocator.next()
        add_vertex(
            root_node,
            cell_id,
            cube_style(palette, stroke_width, size, layer_order, layers),
            layer_x,
            layer_y,
            width,
            height,
        )
        if depth == 0:
            front_id = cell_id

    bbox = node_visual_bbox(node, style_tokens)

    for label in TEXT_FIELD_ORDER:
        text_spec = node.get(label)
        if not text_spec:
            continue
        add_text_cell(
            root_node,
            allocator,
            palette,
            style_tokens,
            text_spec,
            bbox,
            fallback_tier=default_text_tier(label),
            node_width=width,
        )

    return {"cell_id": front_id, "bbox": bbox, "x": base_x, "y": base_y, "w": width, "h": height}


def render_layout_spec(spec: dict) -> ET.Element:
    lint_report = lint_layout_spec(spec)
    if not lint_report["valid"]:
        raise ValueError("Layout spec is invalid; run lint-layout for details")

    palette_errors: list[str] = []
    palette = resolve_palette(spec["style_tokens"]["palette"], palette_errors)
    if palette_errors or palette is None:
        raise ValueError("; ".join(palette_errors))

    mxfile, root_node = build_mxfile(spec)
    allocator = CellIdAllocator()
    node_map: dict[str, dict] = {}

    for node in spec["nodes"]:
        node_map[node["id"]] = render_node(root_node, allocator, node, spec["style_tokens"], palette)

    for connector in spec.get("connectors", []):
        source_anchor = normalize_text_anchor(connector.get("source_anchor", "right"))
        target_anchor = normalize_text_anchor(connector.get("target_anchor", "left"))
        waypoints = connector.get("waypoints") or None
        route = normalize_connector_route(connector, spec["style_tokens"])
        cell_id = allocator.next()
        add_edge(
            root_node,
            cell_id,
            edge_style(
                palette,
                float(spec["style_tokens"]["arrow_width"]),
                source_anchor,
                target_anchor,
                route=route,
                dashed=bool(connector.get("dashed")),
                stroke_color=connector.get("stroke_color"),
                elbow=connector.get("elbow"),
            ),
            node_map[connector["source"]]["cell_id"],
            node_map[connector["target"]]["cell_id"],
            waypoints=waypoints,
        )

    return mxfile


def command_inspect(args: argparse.Namespace) -> int:
    summary = inspect_document(parse_xml(Path(args.input)))
    print_json(summary)
    return 0


def command_validate(args: argparse.Namespace) -> int:
    report = validate_document(parse_xml(Path(args.input)))
    print_json(report)
    return 0 if report["valid"] else 1


def command_rewrite(args: argparse.Namespace) -> int:
    root = parse_xml(Path(args.input))
    rewritten = rewrite_document(root, args.format)
    write_xml(rewritten, Path(args.output))
    print_json(
        {
            "input": str(Path(args.input).resolve()),
            "output": str(Path(args.output).resolve()),
            "format": args.format,
        }
    )
    return 0


def command_lint_layout(args: argparse.Namespace) -> int:
    spec = load_json(Path(args.input))
    report = lint_layout_spec(spec)
    print_json(report)
    return 0 if report["valid"] and (report["review_passed"] or not args.strict) else 1


def command_render_layout(args: argparse.Namespace) -> int:
    spec = load_json(Path(args.input))
    lint_report = lint_layout_spec(spec)
    if not lint_report["valid"] or (args.strict and lint_report["warnings"]):
        print_json(lint_report)
        return 1

    rendered = render_layout_spec(spec)
    if args.format == "compressed":
        rendered = rewrite_document(rendered, "compressed")
    write_xml(rendered, Path(args.output))

    validation = validate_document(rendered)
    result = {
        "input": str(Path(args.input).resolve()),
        "output": str(Path(args.output).resolve()),
        "format": args.format,
        "lint_valid": lint_report["valid"],
        "review_passed": lint_report["review_passed"],
        "lint_warnings": lint_report["warnings"],
        "rendered_valid": validation["valid"],
        "rendered_errors": validation["errors"],
    }
    print_json(result)
    return 0 if validation["valid"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspect, rewrite, validate, and render diagrams.net XML files.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="Print a structural summary of a .drawio XML file")
    inspect_parser.add_argument("input", help="Path to the input .drawio or XML file")
    inspect_parser.set_defaults(func=command_inspect)

    rewrite_parser = subparsers.add_parser("rewrite", help="Rewrite a .drawio file as compressed or uncompressed XML")
    rewrite_parser.add_argument("input", help="Path to the input .drawio or XML file")
    rewrite_parser.add_argument("--output", required=True, help="Path to the rewritten output file")
    rewrite_parser.add_argument("--format", choices=("compressed", "uncompressed"), required=True, help="Target page storage format")
    rewrite_parser.set_defaults(func=command_rewrite)

    validate_parser = subparsers.add_parser("validate", help="Validate page structure, ids, and references")
    validate_parser.add_argument("input", help="Path to the input .drawio or XML file")
    validate_parser.set_defaults(func=command_validate)

    lint_layout_parser = subparsers.add_parser("lint-layout", help="Validate a normalized layout spec and report visual warnings")
    lint_layout_parser.add_argument("input", help="Path to the layout JSON file")
    lint_layout_parser.add_argument("--strict", action="store_true", help="Fail when visual-review warnings are present")
    lint_layout_parser.set_defaults(func=command_lint_layout)

    render_layout_parser = subparsers.add_parser("render-layout", help="Render draw.io XML from a normalized layout spec")
    render_layout_parser.add_argument("input", help="Path to the layout JSON file")
    render_layout_parser.add_argument("--output", required=True, help="Path to the output .drawio file")
    render_layout_parser.add_argument("--format", choices=("compressed", "uncompressed"), default="uncompressed", help="Target output format")
    render_layout_parser.add_argument("--strict", action="store_true", help="Fail instead of rendering when lint warnings are present")
    render_layout_parser.set_defaults(func=command_render_layout)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}, indent=2, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
