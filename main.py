#!/usr/bin/env python3
"""
Main entry point for the prompt2mcp server.
"""

import sys
import asyncio
from prompt2mcp import main

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))