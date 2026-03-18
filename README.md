# drawio-xml-editor

Codex skill for generating and incrementally editing diagrams.net / draw.io `.drawio` XML files.

## Install

Copy this repository's contents into:

```text
~/.codex/skills/drawio-xml-editor/
```

For example on Windows:

```text
C:\Users\<your-name>\.codex\skills\drawio-xml-editor\
```

Then restart Codex.

## What It Supports

- Generate a `.drawio` diagram from a text description
- Incrementally edit an existing `.drawio` file
- Recover a layout spec first, then render diagrams.net XML
- Validate diagram structure before final output

## Core Files

- `SKILL.md`
- `agents/openai.yaml`
- `references/`
- `scripts/drawio_xml_tool.py`
