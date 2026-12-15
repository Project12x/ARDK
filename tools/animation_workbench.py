"""Build a private, offline actor picker beside an ARDK checkout."""
import argparse
from html import escape
import json
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
LIMIT = 8 * 1024 * 1024


def build(files):
    if not 1 <= len(files) <= 16:
        raise ValueError("Select one to sixteen local assembly files")
    tags, labels = [], set()
    total = 0
    for path in files:
        if not path.name.endswith(".assembly.json"):
            raise ValueError(f"Expected a .assembly.json file: {path}")
        with path.open("rb") as source:
            raw = source.read(LIMIT + 1)
        total += len(raw)
        if len(raw) > LIMIT or total > 4 * LIMIT:
            raise ValueError("Maximum 8 MiB per actor, 32 MiB total")
        text = raw.decode("utf-8-sig")
        data = json.loads(text)
        if not isinstance(data, dict) or data.get("schema") != "ardk-assembly-1":
            raise ValueError(f"Invalid assembly: {path}")
        label = path.parent.parent.name if path.name == "actor.assembly.json" else path.name[:-14]
        if not label or label in labels:
            raise ValueError(f"Ambiguous actor name: {path}")
        labels.add(label)
        # Escape script end tags even in user-entered names or notes.
        safe = text.replace("<", r"\u003c")
        tags.append(f'<script type="application/json" data-actor="{escape(label)}">{safe}</script>')
    page = (TOOLS / "animation_editor.html").read_text(encoding="utf8")
    page = page.replace('<script src="animation_', '<script src="../tools/animation_')
    return page.replace("<!-- local-assembly-shelf -->", "\n".join(tags))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assemblies", nargs="+", type=Path)
    try:
        page = build(parser.parse_args().assemblies)
        target = TOOLS.parent / "preview" / "animation.html"
        target.parent.mkdir(exist_ok=True)
        target.write_text(page, encoding="utf8")
        print("Local preview only:", target)
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))
