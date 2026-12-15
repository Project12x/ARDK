"""Local Aseprite MCP desk. One bound ARDK part, one new editable drawing."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import re

from mcp.server.mcpserver import MCPServer


def validate(rows, colors):
    if not (isinstance(colors, list) and 2 <= len(colors) <= 16
            and all(isinstance(c, str) and re.fullmatch('[0-9a-fA-F]{6}', c) for c in colors)):
        raise ValueError("Expected 2..16 RGB inks")
    if not (isinstance(rows, list) and 1 <= len(rows) <= 128
            and all(isinstance(r, str) and re.fullmatch('[0-9a-fA-F]{1,128}', r)
                    and len(r) == len(rows[0]) and max(int(i, 16) for i in r) < len(colors)
                    for r in rows)):
        raise ValueError("Expected a rectangular indexed part up to 128x128")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path)
    parser.add_argument("image")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--aseprite", type=Path, required=True)
    args = parser.parse_args()
    if args.assembly.stat().st_size > 8 << 20:
        parser.error("Oversized assembly")
    bank = json.loads(args.assembly.read_bytes())
    if bank["schema"] != "ardk-assembly-1":
        parser.error("Unsupported assembly")
    part = bank["images"][args.image]
    colors, base = part["palette"], part["rows"]
    validate(base, colors)
    folder = args.folder.resolve(strict=True)
    exe = args.aseprite.resolve(strict=True)
    server = MCPServer("ARDK Aseprite")

    @server.tool()
    def read_part() -> str:
        """Return the selected part. Zero is transparent. Row and column start at zero."""
        return json.dumps(dict(rows=base, palette=colors))

    @server.tool()
    def draw_pose(rows: list[str]) -> str:
        """Draw replacement hex rows in Aseprite. Save new indexed master and RGBA return."""
        validate(rows, colors)
        if len(rows) != len(base) or len(rows[0]) != len(base[0]) or rows == base:
            raise ValueError("Change the drawing within the original bounds")
        outputs = ["edited.aseprite", "edited.png"]
        if any((folder / name).exists() for name in outputs):
            raise FileExistsError("Choose a fresh output folder")
        # Only validated hex digits and dimensions cross into the batch script.
        program = f"""
local s = Sprite({len(rows[0])},{len(rows)},ColorMode.INDEXED)
local inks = {{{','.join('"' + c + '"' for c in colors)}}}
local pal = Palette(#inks)
for i,c in ipairs(inks) do
  pal:setColor(i-1,Color{{r=tonumber(c:sub(1,2),16),g=tonumber(c:sub(3,4),16),
                      b=tonumber(c:sub(5,6),16),a=i==1 and 0 or 255}})
end
s:setPalette(pal)
s.transparentColor=0
local rows = {{{','.join('"' + r + '"' for r in rows)}}}
local im=s.cels[1].image
for y,r in ipairs(rows) do
  for x=1,#r do im:drawPixel(x-1,y-1,tonumber(r:sub(x,x),16)) end
end
s:saveAs("edited.aseprite")
"""
        with TemporaryDirectory(dir=folder) as tmp:
            script = Path(tmp) / "paint.lua"
            script.write_text(program, encoding="ascii")
            for output, command in zip(outputs, (["--script", str(script)],
                            ["edited.aseprite", "--color-mode", "rgb", "--save-as", "edited.png"])):
                proc = subprocess.run([str(exe), "-b", *command], cwd=tmp, capture_output=True,
                                      timeout=30)
                if proc.returncode or not (Path(tmp) / output).is_file():
                    raise RuntimeError((proc.stdout + proc.stderr)[-500:].decode(errors="replace"))
            for name in outputs:
                with (folder / name).open("xb") as out:
                    out.write((Path(tmp) / name).read_bytes())
        return json.dumps(outputs)

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
