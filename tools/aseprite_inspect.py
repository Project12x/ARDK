"""Inspect editable indexed masters via the installed Aseprite Live MCP headless backend."""
import argparse
import asyncio
from datetime import timedelta
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def inspect(args, scratch):
    env = dict(ASEPRITE_MCP_BACKEND="headless", ASEPRITE_MCP_NO_UPDATE_CHECK="1",
               ASEPRITE_PATH=str(args.exe), PYTHONDONTWRITEBYTECODE="1",
               TEMP=scratch, TMP=scratch, TMPDIR=scratch)
    server = StdioServerParameters(command=sys.executable, args=["-B", "-m", "aseprite_live_mcp"], env=env)
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=45)) as client:
            await client.initialize()

            async def invoke(name, **kw):
                result = await client.call_tool(name, kw)
                if result.isError:
                    raise ValueError(result.content[0].text)
                return result.structuredContent or json.loads(result.content[0].text)

            status = await invoke("status")
            if (status.get("backend") != "headless" or not status.get("exists")
                    or Path(status["aseprite_path"]) != args.exe):
                raise ValueError("Unexpected Aseprite backend")
            for source in args.files:
                path = source.resolve(strict=True)
                if path.suffix.lower() != ".aseprite" or not path.is_file():
                    raise ValueError("Select a local .aseprite master")
                info = await invoke("get_sprite_info", file=str(path))
                print(json.dumps(dict(master=str(path), info=info)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    args.exe = args.exe.resolve(strict=True)
    with TemporaryDirectory(dir=args.scratch.resolve(strict=True)) as tmp:
        asyncio.run(inspect(args, tmp))
