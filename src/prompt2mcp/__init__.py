"""
prompt2mcp - MCP Server for VS Code Prompt Files

This package provides an MCP server that converts VS Code prompt files into MCP tools.
Each prompt file becomes a tool that provides instructions to help LLMs complete tasks.
"""

__version__ = "1.0.0"
__author__ = "AI Assistant"
__description__ = "MCP Server that converts VS Code prompt files into MCP tools"

from .server import Prompt2MCPServer, main

__all__ = ["Prompt2MCPServer", "main"]