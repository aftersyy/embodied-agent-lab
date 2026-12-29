"""A one-session, stdio-only MCP server for the simulated tactile bench."""

import argparse
import asyncio
import json
import os
from pathlib import Path

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from .game import ARGS, HELP, Episode


async def serve(run, order):
    episode = None
    server = Server("tactile")

    @server.list_tools()
    async def list_tools():
        return [
            types.Tool(
                name=key,
                description=HELP[key],
                inputSchema={
                    "type": "object",
                    "properties": {
                        k: {
                            "type": "number" if k == "force_N" else "string",
                            "enum": vals,
                        }
                        for k, vals in fields.items()
                    },
                    "additionalProperties": False,
                    "required": list(fields),
                },
            )
            for key, fields in ARGS.items()
        ]

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        # The synchronous handler runs one physical experiment at a time. Validate in Episode.
        nonlocal episode
        try:
            if episode is None:
                episode = Episode(run, order)
            result = episode.call(name, arguments)
        except Exception:  # noqa: BLE001 - never pass internal error text to the model
            if episode is not None:
                episode.done = True
            result = {"status": "equipment_error"}
        return [
            types.TextContent(
                type="text",
                text=json.dumps(result, ensure_ascii=False, allow_nan=False),
            )
        ]

    async with stdio_server() as (rx, tx):
        await server.run(rx, tx, server.create_initialization_options())


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--case", type=Path)
    p = parser.parse_args()
    order = json.loads(p.case.read_text()) if p.case else None
    asyncio.run(serve(p.run, order))
