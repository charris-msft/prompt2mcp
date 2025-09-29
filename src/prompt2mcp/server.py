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
        # Remove .prompt extension and clean up the name
        base_name = self.file_path.stem.replace('.prompt', '')
        
        # Simple conversion: replace spaces and hyphens with underscores, lowercase
        tool_name = base_name.replace(' ', '_').replace('-', '_').lower()
        
        # Remove any double underscores and clean up
        while '__' in tool_name:
            tool_name = tool_name.replace('__', '_')
        
        # Remove leading/trailing underscores
        tool_name = tool_name.strip('_')
        
        return tool_name
    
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
    
    def _enhance_tool_description(self, prompt_file: PromptFile) -> str:
        """Create an enhanced description that tells the LLM when to use this tool."""
        base_description = prompt_file.description
        
        # If no description provided, generate one from content analysis
        if not base_description or base_description == f"Instructions from {prompt_file.file_path.name}":
            base_description = self._generate_smart_description(prompt_file)
        
        # Extract keywords and create trigger phrases
        keywords = self._extract_keywords_from_content(prompt_file.content, prompt_file.name)
        
        # Create trigger phrase with most relevant keywords
        if keywords:
            # Group keywords by type for better organization
            tech_keywords = [k for k in keywords if k in {'azure', 'ai', 'api', 'sdk', 'javascript', 'python', 'react', 'node', 'docker', 'kubernetes'}]
            domain_keywords = [k for k in keywords if k in {'architecture', 'documentation', 'task', 'epic', 'project', 'design', 'planning'}]
            action_keywords = [k for k in keywords if k in {'generate', 'create', 'review', 'analyze', 'breakdown', 'implement', 'deploy'}]
            
            # Use most relevant keywords (prioritize actions, then domains, then tech)
            relevant_keywords = (action_keywords[:2] + domain_keywords[:2] + tech_keywords[:2])[:5]
            
            if relevant_keywords:
                trigger_phrase = f"Use when working with: {', '.join(relevant_keywords)}"
                enhanced = f"{base_description}. {trigger_phrase}"
            else:
                enhanced = base_description
        else:
            enhanced = base_description
        
        # Add mode-specific guidance
        if prompt_file.mode and prompt_file.mode != "agent":
            enhanced += f" (Optimized for {prompt_file.mode} mode)"
        
        # Add model recommendation if specified
        if prompt_file.model:
            enhanced += f" [Works best with {prompt_file.model}]"
            
        return enhanced
    
    def _generate_smart_description(self, prompt_file: PromptFile) -> str:
        """Generate a smart description by analyzing the prompt content."""
        content = prompt_file.content.lower()
        name_parts = prompt_file.name.replace('_', ' ').replace('-', ' ').split()
        
        # Pattern matching for common prompt types
        if 'architecture' in content or 'system' in content or 'design' in content:
            if any(word in name_parts for word in ['epic', 'arch', 'architecture']):
                return "Generate high-level technical architecture specifications and system design documentation"
            else:
                return "Provide architectural guidance and system design recommendations"
        
        elif 'documentation' in content or 'document' in content or 'readme' in content:
            return "Create comprehensive technical documentation following best practices"
        
        elif 'breakdown' in content or 'steps' in content or 'task' in name_parts:
            return "Break down complex tasks into manageable, actionable steps with clear priorities"
        
        elif 'review' in content or 'analyze' in content or 'audit' in content:
            return "Perform thorough code or document reviews with detailed analysis and recommendations"
        
        elif 'azure' in content or 'ai' in content or 'sdk' in content:
            if 'integration' in content or 'connect' in content:
                return "Provide guidance for Azure AI service integrations and SDK implementations"
            else:
                return "Assist with Azure AI development and service configuration"
        
        elif 'generate' in content or 'create' in content or 'build' in content:
            return "Generate code, configurations, or technical deliverables based on specifications"
        
        elif 'test' in content or 'testing' in content or 'qa' in content:
            return "Provide testing strategies, test case generation, and quality assurance guidance"
        
        elif 'deploy' in content or 'deployment' in content or 'devops' in content:
            return "Guide deployment processes, infrastructure setup, and DevOps best practices"
        
        else:
            # Generic description based on name
            action_words = ['generate', 'create', 'build', 'analyze', 'review', 'plan', 'design', 'implement']
            name_lower = prompt_file.name.lower()
            
            for action in action_words:
                if action in name_lower:
                    return f"Specialized tool to {action} solutions based on detailed requirements and context"
            
            return f"Specialized assistant for {' '.join(name_parts)} tasks and requirements"
    
    def _extract_keywords_from_content(self, content: str, name: str) -> List[str]:
        """Extract relevant keywords from prompt content to help LLM understand when to use it."""
        keywords = set()
        content_lower = content.lower()
        
        # Extract from name (convert underscores/hyphens to spaces)
        name_words = name.replace('_', ' ').replace('-', ' ').split()
        keywords.update([word.lower() for word in name_words if len(word) > 2])
        
        # Technology and framework terms
        tech_terms = {
            'azure', 'aws', 'gcp', 'cloud', 'ai', 'ml', 'agents', 'sdk', 'api', 'rest', 'graphql',
            'docker', 'kubernetes', 'container', 'microservices', 'serverless',
            'javascript', 'typescript', 'python', 'java', 'csharp', 'go', 'rust',
            'react', 'vue', 'angular', 'node', 'express', 'fastapi', 'flask', 'django',
            'sql', 'nosql', 'database', 'postgresql', 'mongodb', 'redis',
            'authentication', 'authorization', 'security', 'oauth', 'jwt',
            'testing', 'deployment', 'cicd', 'devops', 'monitoring'
        }
        
        # Domain-specific terms
        domain_terms = {
            'architecture', 'design', 'system', 'software', 'engineering', 'technical',
            'documentation', 'docs', 'readme', 'guide', 'tutorial', 'example',
            'task', 'project', 'planning', 'management', 'workflow', 'process',
            'epic', 'feature', 'requirement', 'specification', 'prd',
            'frontend', 'backend', 'fullstack', 'web', 'mobile', 'desktop',
            'integration', 'service', 'component', 'module', 'library', 'framework'
        }
        
        # Action words that indicate the tool's purpose
        action_terms = {
            'generate', 'create', 'build', 'develop', 'implement', 'design', 'architect',
            'review', 'analyze', 'evaluate', 'assess', 'audit', 'inspect',
            'test', 'validate', 'verify', 'debug', 'troubleshoot',
            'deploy', 'install', 'configure', 'setup', 'initialize',
            'integrate', 'connect', 'authenticate', 'authorize', 'manage', 'handle',
            'document', 'explain', 'describe', 'outline', 'breakdown', 'plan',
            'optimize', 'improve', 'refactor', 'migrate', 'update', 'upgrade'
        }
        
        # Combine all term sets
        all_terms = tech_terms | domain_terms | action_terms
        
        # Find terms in content
        for term in all_terms:
            if term in content_lower:
                keywords.add(term)
        
        # Extract important phrases (look for quoted or emphasized text)
        import re
        
        # Look for quoted phrases
        quoted_phrases = re.findall(r'"([^"]+)"', content)
        for phrase in quoted_phrases[:3]:  # Limit to first 3
            if len(phrase.split()) <= 3:  # Only short phrases
                keywords.add(phrase.lower())
        
        # Look for bold/emphasized text
        emphasized = re.findall(r'\*\*([^*]+)\*\*', content)
        for phrase in emphasized[:3]:  # Limit to first 3
            if len(phrase.split()) <= 3:  # Only short phrases
                keywords.add(phrase.lower())
        
        # Look for headers (markdown)
        headers = re.findall(r'^#+\s+(.+)$', content, re.MULTILINE)
        for header in headers[:3]:  # Limit to first 3 headers
            header_words = header.lower().split()
            keywords.update([word for word in header_words if len(word) > 3])
        
        return list(keywords)[:12]  # Limit to top 12 most relevant
    
    def _generate_parameter_descriptions(self, prompt_file: PromptFile) -> tuple[str, str]:
        """Generate more specific parameter descriptions based on the prompt content."""
        name_lower = prompt_file.name.lower()
        content_lower = prompt_file.content.lower() 
        
        # Analyze content for context clues
        context_patterns = {
            'azure|cloud|aws|gcp': "Cloud platform details, existing infrastructure, or specific services being used",
            'code|programming|development|software': "Existing codebase, repository information, or development environment details",
            'documentation|docs|readme|guide': "Project information, existing documentation, or specific areas to document",
            'architecture|design|system': "System requirements, existing architecture, or technical constraints",
            'task|project|planning|management': "Project scope, timeline, team composition, or organizational context",
            'epic|feature|requirement|specification': "Product requirements, user stories, business objectives, or stakeholder needs",
            'test|testing|qa|quality': "Testing environment, existing test coverage, or quality requirements",
            'deployment|devops|cicd|infrastructure': "Target environment, deployment constraints, or infrastructure details",
            'integration|api|service|microservice': "Existing systems, API specifications, or service dependencies",
            'security|auth|authentication|authorization': "Security requirements, compliance needs, or existing authentication systems"
        }
        
        task_patterns = {
            'generate|create|build|develop|implement': "Specific component, feature, or deliverable you want to generate or create",
            'review|analyze|evaluate|assess|audit': "Specific code, document, system, or process you want reviewed or analyzed",
            'breakdown|plan|organize|structure': "Complex task, project, or problem you want broken down into manageable parts",  
            'document|explain|describe|outline': "Code, process, system, or concept you want documented or explained",
            'architecture|design|architect': "System requirements, constraints, and objectives for the architectural design",
            'integration|connect|integrate': "Systems, services, or components you want to integrate or connect",
            'deploy|setup|configure|install': "Target environment, deployment requirements, or configuration needs",
            'test|validate|verify|debug': "Code, system, or process you want tested, validated, or debugged",
            'optimize|improve|refactor|enhance': "Existing code, system, or process you want to optimize or improve",
            'troubleshoot|diagnose|fix|resolve': "Problem, error, or issue you want to troubleshoot or resolve"
        }
        
        # Find best matching context description
        context_desc = "Additional context, project details, or background information relevant to the task"
        for pattern, desc in context_patterns.items():
            if any(keyword in content_lower or keyword in name_lower for keyword in pattern.split('|')):
                context_desc = desc
                break
        
        # Find best matching task description
        task_desc = "Specific task, question, or objective you want to accomplish using these instructions"
        for pattern, desc in task_patterns.items():
            if any(keyword in content_lower for keyword in pattern.split('|')):
                task_desc = desc
                break
        
        return context_desc, task_desc
    
    def _setup_handlers(self):
        """Set up MCP server message handlers."""
        
        @self.server.list_tools()
        async def handle_list_tools() -> List[types.Tool]:
            """Return list of available tools from prompt files."""
            tools = []
            
            for prompt_file in self.prompt_files.values():
                if not prompt_file.exclude_from_mcp:
                    # Create a more descriptive tool description
                    enhanced_description = self._enhance_tool_description(prompt_file)
                    
                    # Create more specific parameter descriptions
                    context_desc, task_desc = self._generate_parameter_descriptions(prompt_file)
                    
                    tool = types.Tool(
                        name=prompt_file.name,
                        description=enhanced_description,
                        inputSchema={
                            "type": "object",
                            "properties": {
                                "context": {
                                    "type": "string",
                                    "description": context_desc
                                },
                                "task": {
                                    "type": "string", 
                                    "description": task_desc
                                }
                            },
                            "additionalProperties": False
                        }
                    )
                    tools.append(tool)
            
            # Debug: Log tool names for troubleshooting
            for tool in tools:
                logger.info(f"Generated tool: '{tool.name}' from prompt file")
            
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
            
            # Build the response content intelligently
            response_parts = []
            
            # Determine the best way to present this prompt
            content_type = self._analyze_prompt_type(prompt_file)
            
            # Add appropriate header based on content type
            if content_type == "architecture":
                response_parts.append(f"# Architecture Design Instructions")
            elif content_type == "documentation":
                response_parts.append(f"# Documentation Guidelines")
            elif content_type == "task_breakdown":
                response_parts.append(f"# Task Planning Instructions")
            elif content_type == "code_review":
                response_parts.append(f"# Code Review Guidelines")
            else:
                response_parts.append(f"# Instructions from {prompt_file.file_path.name}")
            
            # Add the main prompt content
            response_parts.append(f"\n{prompt_file.content}")
            
            # Add context in a format appropriate for the prompt type
            context = arguments.get("context", "").strip()
            if context:
                if content_type == "architecture":
                    response_parts.append(f"\n\n## System Context\n{context}")
                elif content_type == "documentation":
                    response_parts.append(f"\n\n## Project Context\n{context}")
                elif content_type == "task_breakdown":
                    response_parts.append(f"\n\n## Background Context\n{context}")
                else:
                    response_parts.append(f"\n\n## Additional Context\n{context}")
            
            # Add task in a format appropriate for the prompt type
            task = arguments.get("task", "").strip()
            if task:
                if content_type == "architecture":
                    response_parts.append(f"\n\n## Architecture Requirements\n{task}")
                elif content_type == "documentation":
                    response_parts.append(f"\n\n## Documentation Scope\n{task}")
                elif content_type == "task_breakdown":
                    response_parts.append(f"\n\n## Task to Break Down\n{task}")
                else:
                    response_parts.append(f"\n\n## Specific Task\n{task}")
            
            # Add helpful metadata
            metadata_parts = []
            if prompt_file.mode and prompt_file.mode != "agent":
                metadata_parts.append(f"**Mode**: {prompt_file.mode}")
            
            if prompt_file.model:
                metadata_parts.append(f"**Recommended Model**: {prompt_file.model}")
            
            if prompt_file.tools:
                metadata_parts.append(f"**Associated Tools**: {', '.join(prompt_file.tools)}")
            
            if metadata_parts:
                response_parts.append(f"\n\n---\n*{' | '.join(metadata_parts)}*")
            
            result_content = "\n".join(response_parts)
            
            logger.info(f"Executed tool '{name}' ({content_type}) with context length: {len(context)} chars, task length: {len(task)} chars")
            
            return [types.TextContent(type="text", text=result_content)]
    
    def _analyze_prompt_type(self, prompt_file: PromptFile) -> str:
        """Analyze the prompt to determine its primary type/purpose."""
        content_lower = prompt_file.content.lower()
        name_lower = prompt_file.name.lower()
        
        # Architecture and design
        if any(term in content_lower or term in name_lower for term in 
               ['architecture', 'system design', 'technical spec', 'arch', 'epic']):
            return "architecture"
        
        # Documentation 
        elif any(term in content_lower or term in name_lower for term in 
                 ['documentation', 'docs', 'readme', 'guide', 'document']):
            return "documentation"
        
        # Task breakdown and planning
        elif any(term in content_lower or term in name_lower for term in 
                 ['breakdown', 'steps', 'task', 'plan', 'organize']):
            return "task_breakdown"
        
        # Code review and analysis
        elif any(term in content_lower or term in name_lower for term in 
                 ['review', 'analyze', 'audit', 'inspect', 'evaluate']):
            return "code_review"
        
        # Integration and development
        elif any(term in content_lower or term in name_lower for term in 
                 ['integration', 'sdk', 'api', 'generate', 'create', 'build']):
            return "development"
        
        else:
            return "generic"
    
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
                            # Use the same tool name logic for consistency
                            key = prompt_file.name
                            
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