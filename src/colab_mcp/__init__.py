# Copyright 2026 Google Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import argparse
import asyncio
import datetime
import logging
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from .cli import doctor, install

logger = logging.getLogger(__name__)


def init_logger(logdir):
    directory = Path(logdir)
    directory.mkdir(parents=True, exist_ok=True)
    log_filename = directory / datetime.datetime.now().strftime(
        "colab-mcp.%Y-%m-%d_%H-%M-%S.log"
    )
    logging.basicConfig(
        format="%(asctime)s %(levelname)s:%(message)s",
        datefmt="%m/%d/%Y %I:%M:%S %p",
        filename=log_filename,
        level=logging.INFO,
        encoding="utf-8",
    )
    logger.info("Logging to %s", log_filename)


def parse_args(v):
    parser = argparse.ArgumentParser(
        description="ColabMCP is an MCP server that lets you interact with Colab."
    )
    parser.add_argument(
        "-l",
        "--log",
        help="Log directory (defaults to a new temporary directory).",
        action="store",
        default=None,
    )
    parser.add_argument(
        "-p",
        "--enable-proxy",
        help="Retained for compatibility. The runtime proxy is always enabled.",
        action="store_true",
    )
    parser.add_argument("--version", action="version", version=version("colab-mcp"))
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("doctor")
    for command in ("install", "update", "rollback"):
        sub = commands.add_parser(command)
        sub.add_argument("client", choices=["claude", "codex"])
        sub.add_argument(
            "--ref", required=command == "rollback", default="v" + version("colab-mcp")
        )
    return parser.parse_args(v)


async def main_async():
    args = parse_args(sys.argv[1:])
    if args.command == "doctor":
        return await doctor()
    if args.command:
        return install(args.client, args.ref)
    init_logger(args.log or tempfile.mkdtemp(prefix="colab-mcp-logs-"))

    from fastmcp import FastMCP

    from colab_mcp.session import ColabSessionProxy

    mcp = FastMCP(name="ColabMCP")
    session_mcp = ColabSessionProxy()
    try:
        await session_mcp.start_proxy_server()
        mcp.mount(session_mcp.proxy_server)
        for middleware in session_mcp.middleware:
            mcp.add_middleware(middleware)
        await mcp.run_async(show_banner=False)
    finally:
        await session_mcp.cleanup()


def main() -> None:
    asyncio.run(main_async())
