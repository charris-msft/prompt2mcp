"""
Main entry point for the prompt2mcp module.
"""

import sys
import asyncio
from prompt2mcp.server import main

if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)