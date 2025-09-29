"""
Setup script for prompt2mcp
"""

from setuptools import setup, find_packages
from pathlib import Path

# Read the contents of README file
this_directory = Path(__file__).parent
long_description = (this_directory / "README.md").read_text(encoding='utf-8') if (this_directory / "README.md").exists() else ""

# Read requirements
requirements = []
requirements_file = this_directory / "requirements.txt"
if requirements_file.exists():
    with open(requirements_file, 'r', encoding='utf-8') as f:
        requirements = [line.strip() for line in f if line.strip() and not line.startswith('#')]

setup(
    name="prompt2mcp",
    version="1.0.0",
    author="AI Assistant",
    description="MCP Server that converts VS Code prompt files into MCP tools",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/your-username/prompt2mcp",
    package_dir={"": "src"},
    packages=find_packages(where="src"),
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Software Development :: Libraries",
        "Topic :: Communications",
    ],
    python_requires=">=3.10",
    install_requires=requirements,
    entry_points={
        "console_scripts": [
            "prompt2mcp=prompt2mcp:main",
        ],
    },
    keywords="mcp model-context-protocol vscode prompts ai llm",
    project_urls={
        "Bug Reports": "https://github.com/your-username/prompt2mcp/issues",
        "Source": "https://github.com/your-username/prompt2mcp",
    },
)