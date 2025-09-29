# prompt2mcp - MCP Server for VS Code Prompt Files

This project is a fully functional MCP (Model Context Protocol) server that automatically converts VS Code prompt files (.prompt.md) into MCP tools.

## Project Status: ✅ COMPLETE & ENHANCED

The server has been successfully implemented, tested, and enhanced with intelligent content analysis for diverse prompt types.

### ✅ Implemented Features
- **Multi-location scanning**: Automatically discovers prompt files in VS Code workspace (`.github/prompts`) and user profile directories
- **Cross-platform support**: Works on Windows, macOS, and Linux with proper path handling
- **YAML frontmatter parsing**: Extracts metadata including description, mode, model, and tools
- **Smart exclusion**: Respects `prompt2mcp:false` flag (at file start or in frontmatter)
- **Hot reloading**: File system monitoring with automatic tool list updates
- **Intelligent analysis**: Automatically categorizes prompts (architecture, documentation, task planning, etc.)
- **Smart descriptions**: Generates contextual descriptions and parameter hints based on prompt content
- **Diverse prompt support**: Handles technical, creative, planning, and specialized prompt types
- **Proper MCP protocol**: Full MCP server implementation with tool discovery and execution
- **Development setup**: Editable installation, VS Code tasks, and MCP Inspector integration

### 🏗️ Architecture
- **Main server**: `src/prompt2mcp/server.py` - Core MCP server implementation
- **Package structure**: Proper Python package with `__init__.py` and `__main__.py`
- **Configuration**: `pyproject.toml` for modern Python packaging
- **Examples**: Sample prompt files demonstrating features and exclusion
- **Development tools**: VS Code tasks, MCP Inspector integration, virtual environment

### 🚀 Usage
- **Run server**: `python -m prompt2mcp`
- **Test with inspector**: `npx @modelcontextprotocol/inspector python -m prompt2mcp`
- **Install for development**: `pip install -e .`
- **VS Code tasks**: Available for running, testing, and development

### 📁 File Structure
```
prompt2mcp/
├── src/prompt2mcp/          # Main package
├── examples/                # Example prompt files
├── .vscode/                 # VS Code configuration with tasks and MCP config
├── .github/                 # Project documentation
├── requirements.txt         # Dependencies
├── pyproject.toml          # Package configuration
├── README.md               # User documentation
└── USAGE.md                # Detailed usage instructions
```

### 🔧 Development Notes
- Python 3.10+ required
- Uses MCP SDK 1.2.0+
- Implements proper async/await patterns
- Follows MCP protocol specifications
- Includes comprehensive error handling and logging
- File watching with cross-platform compatibility