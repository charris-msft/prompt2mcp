# Usage Instructions for prompt2mcp

## 🚀 Quick Start

### 1. Installation and Setup

```bash
# Clone or navigate to the project directory
cd prompt2mcp

# Using uv (recommended)
uv sync

# Alternative: Traditional Python setup
python -m venv .venv
.venv\Scripts\Activate.ps1  # Windows
# source .venv/bin/activate  # macOS/Linux
pip install -e .
```

### 2. Running the Server

#### Option A: Direct Execution
```bash
# Run with uv (recommended)
uv run python -m prompt2mcp

# Or run directly if using traditional setup
python -m prompt2mcp
```

#### Option B: With MCP Inspector (for testing)
```bash
# Test with MCP Inspector web interface using uv
npx @modelcontextprotocol/inspector uv run python -m prompt2mcp

# Or without uv
npx @modelcontextprotocol/inspector python -m prompt2mcp
```
Then open http://localhost:5173 to interact with the server.

#### Option C: VS Code Tasks
Use the predefined VS Code tasks:
- **Run MCP Server**: Starts the server in the background
- **Test MCP Server with Inspector**: Launches with web interface for testing
- **Install Dependencies**: Reinstalls the package in development mode

### 3. Configuration with MCP Clients

#### Claude Desktop Configuration
Add to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "prompt2mcp": {
      "command": "uv",
      "args": ["run", "--directory", "d:\\git\\mcp\\prompt2mcp", "python", "-m", "prompt2mcp"]
    }
  }
}
```

#### VS Code MCP Configuration
The project includes `.vscode/mcp.json` for VS Code MCP extension support.

## 📁 Creating Prompt Files

### Supported Locations
The server automatically scans these directories:

**Workspace Prompts:**
- `.github/prompts/` (in current workspace and parent directories)

**User Profile Prompts:**
- Windows: `%APPDATA%\Code\User\prompts\` or `%APPDATA%\Code - Insiders\User\prompts\`
- macOS: `~/Library/Application Support/Code/User/prompts/`
- Linux: `~/.config/Code/User/prompts/`

### Prompt File Format

#### Basic Prompt
```markdown
# My Custom Prompt

This is the instruction content that will be provided to the AI.
You can include detailed instructions, examples, and guidelines here.
```

#### Advanced Prompt with Metadata
```markdown
---
description: "Custom instructions for code review"
mode: "edit"
model: "claude-3-5-sonnet"
tools: ["filesystem", "search"]
---

# Code Review Instructions

Please review this code for:
- Security vulnerabilities
- Performance issues
- Best practices compliance

## Review Checklist
- [ ] Code follows style guidelines
- [ ] No obvious bugs or logical errors
- [ ] Proper error handling
```

### Excluding Prompts

#### Method 1: File Beginning
```markdown
prompt2mcp:false

# This prompt won't become an MCP tool
Instructions here...
```

#### Method 2: YAML Frontmatter
```markdown
---
description: "Internal notes only"
prompt2mcp: false
---

# This prompt won't become an MCP tool
Instructions here...
```

## 🛠️ Using Generated Tools

### Tool Parameters
Each prompt becomes an MCP tool with these parameters:

- **context** (optional): Additional context or information to consider
- **task** (optional): Specific task or question to address

### Example Tool Usage
When an MCP client calls the tool `code_documentation_generator`:

```json
{
  "name": "code_documentation_generator",
  "arguments": {
    "context": "This is a Python web API using FastAPI",
    "task": "Generate comprehensive API documentation"
  }
}
```

The tool returns the prompt content with the context and task included.

## 🔍 Monitoring and Debugging

### Log Output
The server logs to stderr (visible in terminal):
- Discovered prompt files and directories
- File system changes and updates
- Tool executions and errors

### Hot Reloading
The server automatically detects:
- New prompt files added
- Existing prompt files modified
- Prompt files deleted

Changes trigger tool list updates without restarting the server.

### Testing Tools
Use the MCP Inspector to:
- View all available tools
- Test tool execution
- Monitor server communication
- Debug issues

## 🔧 Development

### Project Structure
```
prompt2mcp/
├── src/prompt2mcp/          # Main package
│   ├── __init__.py          # Package initialization
│   ├── __main__.py          # Module entry point
│   └── server.py            # MCP server implementation
├── examples/                # Example prompt files
├── .vscode/                 # VS Code configuration
├── requirements.txt         # Dependencies
├── pyproject.toml          # Package configuration
└── README.md               # Documentation
```

### Development Workflow
1. Make changes to the server code
2. Reinstall: `pip install -e .`
3. Test with inspector: `npx @modelcontextprotocol/inspector python -m prompt2mcp`
4. Verify tools are working correctly

### Adding Features
Key areas for customization:
- **Prompt scanning logic**: Modify `_get_prompt_directories()` and `_scan_prompt_files()`
- **Tool generation**: Update `handle_list_tools()` and `handle_call_tool()`
- **File watching**: Enhance `PromptFileHandler` for advanced monitoring

## ❓ Troubleshooting

### Common Issues

**No tools found:**
- Check prompt file locations
- Verify `.prompt.md` extension
- Ensure no `prompt2mcp:false` exclusion

**Server won't start:**
- Check Python version (requires 3.10+)
- Verify dependencies installed
- Check stderr for error messages

**Tools not updating:**
- File watching may not be working
- Try restarting the server
- Check file permissions

**Import errors:**
- Run `pip install -e .` to reinstall in development mode
- Ensure virtual environment is activated
- Check Python path configuration

### Getting Help
- Check server logs (stderr output)
- Test with MCP Inspector for debugging
- Verify prompt file syntax and metadata
- Ensure MCP client configuration is correct