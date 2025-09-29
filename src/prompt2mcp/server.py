#!/usr/bin/env python3
"""
MCP Server that converts VS Code prompt files into MCP tools.

This server scans for .prompt.md files in VS Code workspace and user locations,
and dynamically creates MCP tools from them. Each prompt file becomes a tool
that provides instructions to help LLMs complete tasks.
"""

import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, TYPE_CHECKING
import yaml
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileModifiedEvent, FileCreatedEvent, FileDeletedEvent

if TYPE_CHECKING:
    from watchdog.observers import Observer as ObserverType

import mcp.types as types
from mcp.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions
import mcp.server.stdio

# Configure logging to stderr (not stdout for STDIO transport)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stderr
)
logger = logging.getLogger("prompt2mcp")

class PromptFileHandler(FileSystemEventHandler):
    """Handles file system events for prompt files."""
    
    def __init__(self, server_instance):
        self.server_instance = server_instance
        super().__init__()
    
    def on_modified(self, event):
        if not event.is_directory and event.src_path.endswith('.prompt.md'):
            logger.info(f"Prompt file modified: {event.src_path}")
            self._schedule_refresh()
    
    def on_created(self, event):
        if not event.is_directory and event.src_path.endswith('.prompt.md'):
            logger.info(f"Prompt file created: {event.src_path}")
            self._schedule_refresh()
    
    def on_deleted(self, event):
        if not event.is_directory and event.src_path.endswith('.prompt.md'):
            logger.info(f"Prompt file deleted: {event.src_path}")
            self._schedule_refresh()
    
    def _schedule_refresh(self):
        """Schedule a refresh in a thread-safe way."""
        try:
            # Get the current event loop or create a new one
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.create_task(self.server_instance.refresh_tools())
            else:
                # If no loop is running, just refresh synchronously
                self.server_instance._scan_prompt_files()
        except RuntimeError:
            # No event loop available, just refresh synchronously
            self.server_instance._scan_prompt_files()

class PromptFile:
    """Represents a VS Code prompt file with metadata and content."""
    
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.name = self._extract_name()
        self.description = ""
        self.content = ""
        self.mode = "agent"  # Default mode
        self.model = None
        self.tools = []
        self.exclude_from_mcp = False
        
        self._parse_file()
    
    def _extract_name(self) -> str:
        """Extract tool name from filename."""
        return self.file_path.stem.replace('.prompt', '').replace('-', '_').replace(' ', '_')
    
    def _parse_file(self) -> None:
        """Parse the prompt file to extract metadata and content."""
        try:
            with open(self.file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Check for exclusion flag at the beginning
            if content.strip().startswith('prompt2mcp:false'):
                self.exclude_from_mcp = True
                return
            
            # Split frontmatter and content
            parts = content.split('---', 2)
            
            if len(parts) >= 3 and parts[0].strip() == '':
                # Has YAML frontmatter
                try:
                    frontmatter = yaml.safe_load(parts[1])
                    self.content = parts[2].strip()
                    
                    if isinstance(frontmatter, dict):
                        self.description = frontmatter.get('description', '')
                        self.mode = frontmatter.get('mode', 'agent')
                        self.model = frontmatter.get('model')
                        self.tools = frontmatter.get('tools', [])
                        
                        # Check for exclusion in frontmatter
                        if frontmatter.get('prompt2mcp') is False:
                            self.exclude_from_mcp = True
                            return
                
                except yaml.YAMLError as e:
                    logger.warning(f"Failed to parse YAML frontmatter in {self.file_path}: {e}")
                    self.content = content.strip()
            else:
                # No frontmatter, entire content is the prompt
                self.content = content.strip()
            
            # Use filename as description if not provided
            if not self.description:
                self.description = f"Instructions from {self.file_path.name}"
                
        except Exception as e:
            logger.error(f"Error parsing prompt file {self.file_path}: {e}")
            self.exclude_from_mcp = True

class Prompt2MCPServer:
    """MCP Server that converts VS Code prompt files to MCP tools."""
    
    def __init__(self):
        self.server = Server("prompt2mcp")
        self.prompt_files: Dict[str, PromptFile] = {}
        self.file_observer = None
        self.watched_directories: List[Path] = []
        
        # Set up MCP server handlers
        self._setup_handlers()
    
    def _setup_handlers(self):
        """Set up MCP server message handlers."""
        
        @self.server.list_tools()
        async def handle_list_tools() -> List[types.Tool]:
            """Return list of available tools from prompt files."""
            tools = []
            
            for prompt_file in self.prompt_files.values():
                if not prompt_file.exclude_from_mcp:
                    tool = types.Tool(
                        name=prompt_file.name,
                        description=prompt_file.description,
                        inputSchema={
                            "type": "object",
                            "properties": {
                                "context": {
                                    "type": "string",
                                    "description": "Additional context or information to consider with these instructions"
                                },
                                "task": {
                                    "type": "string", 
                                    "description": "Specific task or question to address using these instructions"
                                }
                            },
                            "additionalProperties": False
                        }
                    )
                    tools.append(tool)
            
            logger.info(f"Returning {len(tools)} tools from prompt files")
            return tools
        
        @self.server.call_tool()
        async def handle_call_tool(name: str, arguments: dict) -> List[types.TextContent]:
            """Execute a tool by returning the prompt file content as instructions."""
            
            if name not in self.prompt_files:
                raise ValueError(f"Tool '{name}' not found")
            
            prompt_file = self.prompt_files[name]
            
            if prompt_file.exclude_from_mcp:
                raise ValueError(f"Tool '{name}' is excluded from MCP")
            
            # Build the response content
            response_parts = []
            
            # Add the main prompt content
            response_parts.append(f"# Instructions from {prompt_file.file_path.name}\n")
            response_parts.append(prompt_file.content)
            
            # Add context if provided
            context = arguments.get("context", "").strip()
            if context:
                response_parts.append(f"\n\n## Additional Context\n{context}")
            
            # Add specific task if provided
            task = arguments.get("task", "").strip()
            if task:
                response_parts.append(f"\n\n## Specific Task\n{task}")
            
            # Add metadata information
            if prompt_file.mode != "agent":
                response_parts.append(f"\n\n*Note: This prompt is designed for '{prompt_file.mode}' mode.*")
            
            if prompt_file.model:
                response_parts.append(f"\n\n*Recommended model: {prompt_file.model}*")
            
            if prompt_file.tools:
                response_parts.append(f"\n\n*Associated tools: {', '.join(prompt_file.tools)}*")
            
            result_content = "\n".join(response_parts)
            
            logger.info(f"Executed tool '{name}' with context length: {len(context)} chars, task length: {len(task)} chars")
            
            return [types.TextContent(type="text", text=result_content)]
    
    def _get_prompt_directories(self) -> List[Path]:
        """Get list of directories to scan for prompt files."""
        directories = []
        
        # VS Code workspace prompts (.github/prompts in current workspace)
        workspace_dirs = []
        
        # Try to detect workspace from current directory
        current_path = Path.cwd()
        while current_path != current_path.parent:
            github_prompts = current_path / ".github" / "prompts"
            if github_prompts.exists():
                workspace_dirs.append(github_prompts)
                logger.info(f"Found workspace prompts directory: {github_prompts}")
            current_path = current_path.parent
        
        # Also check for additional workspace prompt locations
        # This would be configured via chat.promptFilesLocations setting
        # but we'll just scan common locations for now
        
        directories.extend(workspace_dirs)
        
        # VS Code user profile prompts
        user_profile_dirs = []
        
        if sys.platform == "win32":
            # Windows: %APPDATA%\Code\User\prompts or %APPDATA%\Code - Insiders\User\prompts
            appdata = os.environ.get("APPDATA")
            if appdata:
                for code_variant in ["Code", "Code - Insiders"]:
                    user_prompts = Path(appdata) / code_variant / "User" / "prompts"
                    if user_prompts.exists():
                        user_profile_dirs.append(user_prompts)
                        logger.info(f"Found user prompts directory: {user_prompts}")
        
        elif sys.platform == "darwin":
            # macOS: ~/Library/Application Support/Code/User/prompts
            home = Path.home()
            for code_variant in ["Code", "Code - Insiders"]:
                user_prompts = home / "Library" / "Application Support" / code_variant / "User" / "prompts"
                if user_prompts.exists():
                    user_profile_dirs.append(user_prompts)
                    logger.info(f"Found user prompts directory: {user_prompts}")
        
        else:
            # Linux: ~/.config/Code/User/prompts
            home = Path.home()
            for code_variant in ["Code", "code-insiders"]:
                user_prompts = home / ".config" / code_variant / "User" / "prompts"
                if user_prompts.exists():
                    user_profile_dirs.append(user_prompts)
                    logger.info(f"Found user prompts directory: {user_prompts}")
        
        directories.extend(user_profile_dirs)
        
        # Remove duplicates and ensure directories exist
        unique_dirs = []
        for directory in directories:
            if directory.exists() and directory not in unique_dirs:
                unique_dirs.append(directory)
        
        logger.info(f"Scanning {len(unique_dirs)} directories for prompt files")
        return unique_dirs
    
    def _scan_prompt_files(self) -> None:
        """Scan directories for prompt files and load them."""
        self.prompt_files.clear()
        
        directories = self._get_prompt_directories()
        
        for directory in directories:
            try:
                for prompt_path in directory.rglob("*.prompt.md"):
                    if prompt_path.is_file():
                        logger.info(f"Found prompt file: {prompt_path}")
                        
                        prompt_file = PromptFile(prompt_path)
                        
                        if not prompt_file.exclude_from_mcp:
                            # Use relative path from directory as key to avoid conflicts
                            relative_path = prompt_path.relative_to(directory)
                            key = str(relative_path).replace('/', '_').replace('\\', '_').replace('.prompt.md', '')
                            key = key.replace('-', '_').replace(' ', '_')
                            
                            # Ensure unique keys
                            original_key = key
                            counter = 1
                            while key in self.prompt_files:
                                key = f"{original_key}_{counter}"
                                counter += 1
                            
                            self.prompt_files[key] = prompt_file
                            logger.info(f"Loaded prompt file '{key}': {prompt_file.description}")
                        else:
                            logger.info(f"Excluded prompt file: {prompt_path}")
            
            except Exception as e:
                logger.error(f"Error scanning directory {directory}: {e}")
        
        logger.info(f"Loaded {len(self.prompt_files)} prompt files as MCP tools")
    
    def _setup_file_watching(self) -> None:
        """Set up file system watching for prompt files."""
        if self.file_observer:
            self.file_observer.stop()
            self.file_observer = None
        
        directories = self._get_prompt_directories()
        
        if directories:
            self.file_observer = Observer()
            handler = PromptFileHandler(self)
            
            for directory in directories:
                try:
                    self.file_observer.schedule(handler, str(directory), recursive=True)
                    self.watched_directories.append(directory)
                    logger.info(f"Watching directory for changes: {directory}")
                except Exception as e:
                    logger.error(f"Failed to watch directory {directory}: {e}")
            
            self.file_observer.start()
            logger.info("File watching started")
    
    async def refresh_tools(self) -> None:
        """Refresh the list of tools from prompt files."""
        logger.info("Refreshing tools from prompt files")
        self._scan_prompt_files()
        
        # Notify clients that tools have changed (if session is available)
        try:
            if hasattr(self.server, 'request_context') and self.server.request_context and hasattr(self.server.request_context, 'session'):
                await self.server.request_context.session.send_notification(
                    types.ToolsListChangedNotification()
                )
                logger.info("Sent tools list changed notification")
            else:
                logger.debug("No active session to send notification to")
        except Exception as e:
            logger.debug(f"Could not send tools list changed notification: {e}")
    
    async def run(self) -> None:
        """Run the MCP server."""
        logger.info("Starting prompt2mcp server")
        
        # Initial scan for prompt files
        self._scan_prompt_files()
        
        # Set up file watching
        self._setup_file_watching()
        
        # Run the server
        async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
            logger.info("MCP server running on stdio")
            await self.server.run(
                read_stream,
                write_stream,
                InitializationOptions(
                    server_name="prompt2mcp",
                    server_version="1.0.0",
                    capabilities=self.server.get_capabilities(
                        notification_options=NotificationOptions(
                            tools_changed=True
                        ),
                        experimental_capabilities={}
                    )
                )
            )

async def main():
    """Main entry point."""
    server = Prompt2MCPServer()
    try:
        await server.run()
    except KeyboardInterrupt:
        logger.info("Server shutdown requested")
    except Exception as e:
        logger.error(f"Server error: {e}")
        import traceback
        logger.error(f"Full traceback: {traceback.format_exc()}")
        return 1
    finally:
        if server.file_observer:
            server.file_observer.stop()
            server.file_observer.join()
    
    return 0

if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)