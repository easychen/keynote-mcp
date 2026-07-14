#!/usr/bin/env python3
"""Start the stdio MCP server without writing prompts to protocol stdout."""

import asyncio
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

from src.server import main

if __name__ == "__main__":
    asyncio.run(main())
