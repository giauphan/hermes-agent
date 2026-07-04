<div align="center">

# CodeAtlas MCP Enterprise

**Enterprise-Grade, Local-First MCP Server for AI-Powered Code Intelligence**

[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Node.js](https://img.shields.io/badge/node-%3E%3D18-brightgreen)](https://nodejs.org)
[![TypeScript](https://img.shields.io/badge/typescript-%5E5.4-blue)](https://www.typescriptlang.org/)
[![MCP](https://img.shields.io/badge/MCP-Model%20Context%20Protocol-purple)](https://modelcontextprotocol.io)
[![npm](https://img.shields.io/npm/v/codeatlas-enterprise)](https://www.npmjs.com/package/codeatlas-enterprise)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/giauphan/codeatlas-mcp-enterprise/pulls)

**CodeAtlas MCP Enterprise** is an ultra-lightweight, local-first [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server that securely indexes your codebase, performs deep AST-based analysis, and provides 20+ intelligent tools for AI code assistants. **Your source code never leaves your machine.**

</div>

---

## 📋 Table of Contents

- [Why CodeAtlas MCP?](#-why-codeatlas-mcp)
- [Features](#-features)
- [Architecture Overview](#-architecture-overview)
- [Quick Start](#-quick-start)
- [Authentication](#-authentication)
- [AI Editor Integration](#-ai-editor-integration)
  - [Cursor](#cursor)
  - [Claude Desktop](#claude-desktop)
  - [VS Code / Windsurf / Copilot](#vs-code--windsurf--copilot)
- [MCP Tools Reference](#-mcp-tools-reference)
  - [Analysis & Indexing](#analysis--indexing)
  - [Code Exploration](#code-exploration)
  - [Dependency & Impact Analysis](#dependency--impact-analysis)
  - [Visualization & Diagrams](#visualization--diagrams)
  - [Memory & Persistence](#memory--persistence)
  - [Security & Architecture](#security--architecture)
  - [Project Operations](#project-operations)
- [Security Model](#-security-model)
- [Multi-Tenant Mode](#-multi-tenant-mode)
- [Environment Configuration](#-environment-configuration)
- [How It Works](#-how-it-works)
- [License](#-license)

---

## 🎯 Why CodeAtlas MCP?

AI code assistants are powerful — but they work best with **context**. CodeAtlas gives them X-ray vision into your codebase by:

- **Indexing locally** — AST parsing runs entirely on your machine. No source code ever leaves your network.
- **Speaking MCP** — A standard protocol supported by Cursor, Claude Desktop, VS Code, Windsurf, and Copilot.
- **Being lightweight** — Installs in seconds, runs instantly, and auto-discovers your workspace.
- **Remembering across sessions** — The Dreaming Memory system persists AI learnings, mistakes, and business rules so your assistant gets smarter over time.

> **🔒 Privacy First:** Your proprietary code stays on your local machine. Only computed metadata (entity names, file paths, dependency graphs) is synced to your enterprise server over HTTPS.

---

## ✨ Features

| Feature | Description |
|---------|-------------|
| 🔒 **Local-First Parsing** | AST analysis runs in-process on your machine. Source code never leaves your environment. |
| 🔌 **MCP Protocol** | Drop-in compatible with Cursor, Claude Desktop, VS Code, Windsurf, and GitHub Copilot. |
| 🚀 **Ultra-Lightweight** | Installs globally via npm, runs in under a second. |
| 🔐 **API Key Authentication** | Secure Bearer token auth. Provide via `CODEATLAS_API_KEY` env var, `.env` file, or CLI arg. |
| 📁 **Auto Workspace Discovery** | Automatically detects open IDE workspaces and sub-projects with `.git` repos. |
| 🔍 **AST-Based Code Analysis** | Full parser support for **JavaScript/TypeScript**, **Python**, and **PHP**. |
| 🧠 **Dreaming Memory System** | Persistent AI memory — save mistakes, preferences, knowledge, and patterns across conversations. |
| 🏠 **Multi-Tenant Support** | Run isolated indexing environments for different teams or organizations. |
| 📊 **Mermaid Diagram Generation** | Auto-generate system flowcharts and sequence diagrams from code analysis. |
| 🛡️ **Enterprise Security Scanner** | Scan all projects for hardcoded secrets, unsafe functions, circular dependencies, and god objects. |
| 🔄 **Remote Sync** | Computed metadata syncs to your CodeAtlas Enterprise Server via HTTPS. |
| 👁️ **File Watcher** | Optional live file watching for real-time re-indexing. |
| 🧹 **Graceful Shutdown** | PID guard prevents duplicate instances; clean cleanup of watchers and temp files. |

---

## 🏗 Architecture Overview

```
┌─────────────────────────────────────────────────────┐
│                   Your Machine                       │
│                                                      │
│  ┌─────────────┐    ┌──────────────────────────────┐ │
│  │  AI Editor   │◄──►│  CodeAtlas MCP Enterprise    │ │
│  │  (Cursor,    │    │                              │ │
│  │   Claude,    │    │  • AST Parsing (JS/TS,       │ │
│  │   VS Code)   │    │    Python, PHP)              │ │
│  └─────────────┘    │  • Dependency Graph           │ │
│                      │  • Security Scanner          │ │
│                      │  • Dreaming Memory           │ │
│                      │  • Mermaid Diagrams          │ │
│                      └──────────┬───────────────────┘ │
│                                 │ HTTPS (metadata only)│
└─────────────────────────────────┼─────────────────────┘
                                  │
                    ┌─────────────▼──────────────┐
                    │  CodeAtlas Enterprise       │
                    │  Server (Remote)            │
                    │  • Knowledge Graph (Oracle) │
                    │  • Episodic Memories        │
                    │  • Shared Project DB        │
                    └────────────────────────────┘
```

---

## 🚀 Quick Start

### Prerequisites

- **Node.js** 18+ (LTS recommended)
- **npm** (or yarn, pnpm)
- A **CodeAtlas Enterprise API Key**

### Installation

```bash
npm install -g codeatlas-enterprise
```

This installs two CLI binaries: `codeatlas-mcp` and `codeatlas-enterprise`.

### Run the Server

```bash
# Set your API key
export CODEATLAS_API_KEY="your_api_key_here"

# Start in stdio mode (for AI editors)
codeatlas-mcp
```

The server will:
1. Start the MCP transport layer
2. Detect workspace roots from your connected IDE
3. Auto-index discovered `.git` projects
4. Listen for MCP tool invocations from your AI assistant

> **💡 Tip:** The server outputs diagnostic logs to `~/.codeatlas/mcp.log` and uses a PID guard in `~/.codeatlas/mcp.pid` to prevent duplicate instances.

---

## 🔑 Authentication

Provide your API key via any of these methods (listed in order of precedence):

### 1. Environment Variable (recommended)

```bash
export CODEATLAS_API_KEY="your_api_key_here"
```

### 2. Local `.env` File

Create a `.env` file in the directory where you run the server:

```env
CODEATLAS_API_KEY="your_api_key_here"
```

### 3. CLI Argument

```bash
codeatlas-mcp --apiKey="your_api_key_here"
```

> **⚠️ Security Note:** Passing API keys via CLI arguments exposes them to all users on the system via `ps aux`. Prefer environment variables.

---

## 🛠 AI Editor Integration

### Cursor

Add to your project's `.cursor/mcp.json` or global Cursor MCP config:

```json
{
  "mcpServers": {
    "codeatlas": {
      "command": "codeatlas-mcp",
      "args": ["--apiKey", "YOUR_API_KEY_HERE"]
    }
  }
}
```

### Claude Desktop

Add to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "codeatlas": {
      "command": "codeatlas-mcp",
      "args": ["--apiKey", "YOUR_API_KEY_HERE"]
    }
  }
}
```

### VS Code / Windsurf / Copilot

Add to your user or workspace MCP settings (`mcp.json` or `.vscode/mcp.json`):

```json
{
  "servers": {
    "codeatlas": {
      "type": "stdio",
      "command": "codeatlas-mcp",
      "args": ["--apiKey", "YOUR_API_KEY_HERE"]
    }
  }
}
```

### CLI Execution (Manual)

```bash
codeatlas-mcp --apiKey="YOUR_API_KEY_HERE"
```

You can also specify a project directory:

```bash
codeatlas-mcp --projectDir=/path/to/your/project
```

---

## 🔧 MCP Tools Reference

CodeAtlas MCP Enterprise exposes **23 powerful tools** organized by category:

### Analysis & Indexing

| Tool | Description |
|------|-------------|
| **`analyze`** | Perform deep code analysis on a local project directory. Generates AST analysis in memory and syncs to CodeAtlas Cloud. |
| **`list_projects`** | List all analyzed projects with names, paths, and last analysis timestamps. |

### Code Exploration

| Tool | Description |
|------|-------------|
| **`get_project_structure`** | Get all modules, classes, functions, and variables in the analyzed project, filterable by entity type. |
| **`search_entities`** | Search for functions, classes, modules, or variables by name with fuzzy matching. |
| **`get_file_entities`** | Get all entities defined in a specific file — shows everything a file contains. |
| **`code_search`** | Full-text search across actual source file contents (comments, strings, function bodies, etc.). Unlike `search_entities`, this searches the actual code. |
| **`project_context`** | One-shot comprehensive project overview — package.json deps, config files, README, git branch, stats. Saves 5–10 read calls. |

### Dependency & Impact Analysis

| Tool | Description |
|------|-------------|
| **`get_dependencies`** | Get import/call/containment/implements relationships between entities. Filter by source, target, or relationship type. |
| **`get_callers`** | The _reverse dependency_ view — find everything that calls or references a symbol. Use before refactoring or deleting code. Supports up to 5 levels of depth. |
| **`get_callees`** | The _forward dependency_ view — find everything a function or class imports or calls. Understand dependencies before modifying code. |
| **`impact_analysis`** | Full **blast radius** analysis — traces BOTH callers and callees in one view. Also finds related test files. Use before any significant code change. |

### Visualization & Diagrams

| Tool | Description |
|------|-------------|
| **`generate_system_flow`** | Auto-generate a **Mermaid flowchart** showing how modules, classes, and functions connect at the system level. |
| **`trace_feature_flow`** | Trace the complete **execution flow** of a feature (e.g., "login", "payment", "upload") — finds related files, classes, and functions ordered by dependency chain. |
| **`generate_feature_flow_diagram`** | Generate a Mermaid **flowchart or sequence diagram** for a feature's execution flow — entry point → controller → service → model. The best tool for understanding HOW a feature works step-by-step. |

### Memory & Persistence

| Tool | Description |
|------|-------------|
| **`sync_system_memory`** | Auto-generate system documentation and save it to CodeAtlas Cloud. Creates business rules and changelogs that persist across AI conversations. |
| **`get_system_memory`** | Retrieve episodic memories (business rules and changelogs) from CodeAtlas Cloud / Oracle Knowledge Graph. |
| **`save_dream_memory`** | Save a "dream" memory — a mistake, preference, knowledge, or pattern — for long-term AI recall across sessions. |
| **`query_dream_memories`** | Semantic search over previously saved dream memories. Find relevant context from past conversations. |

### Security & Architecture

| Tool | Description |
|------|-------------|
| **`detect_architectural_smells`** | Automatically detect architectural weaknesses: circular dependencies, God objects, and dead code using Knowledge Graph reasoning. |
| **`scan_enterprise_vulnerabilities`** | Enterprise-grade scanner — scans all analyzed projects for security vulnerabilities, hardcoded secrets, unsafe functions, and architectural problems. Features admin insights and security scoring. |

### Project Operations

| Tool | Description |
|------|-------------|
| **`run_script`** | Run an npm/pnpm/yarn script from `package.json` — returns exit code, stdout/stderr, and duration. |
| **`git_changes`** | Get recent git activity — last N commits, uncommitted changes (modified/added/deleted), branch status (ahead/behind). Saves multiple git commands. |

---

## 🛡 Security Model

CodeAtlas MCP Enterprise was designed with a **Zero-Trust, Local-First** security architecture:

### 🔒 No Source Code Transmission
- **All AST parsing happens locally** in your Node.js process.
- Raw source files are **never uploaded**, transmitted, or stored remotely.
- Only computed metadata (entity names, file paths, relationship graphs) is synced.

### 🔐 No Credential Exposure
- **Zero database credentials** are bundled in this package.
- No SQL connection strings, Firebase configs, or private server schemas.
- All remote sync uses standard HTTPS REST with Bearer Token validation.

### 🛡️ API Key Protection
- Multiple secure key delivery methods (env vars > `.env` files > CLI args).
- CLI argument passing is **discouraged** in production (visible via `ps aux`).
- All sync traffic encrypted over HTTPS.

### 🧹 PID Guard
- Prevents duplicate MCP server instances from consuming excessive memory.
- Automatically cleans up stale PID files on startup.
- Graceful shutdown removes the PID file and stops the file watcher.

### 📁 Safe Path Guards
- Refuses to analyze system-level directories (home dir, root, `/home`).
- Automatically ignores `node_modules`, `venv`, `.venv`, and `dist` directories.
- Skips IDE system and extensions directories.

---

## 🏠 Multi-Tenant Mode

CodeAtlas MCP Enterprise supports multi-tenant deployments for teams and organizations:

```bash
export CODEATLAS_MULTI_TENANT=true
export CODEATLAS_PROJECTS_ROOT=./tenants
```

In multi-tenant mode, each team or organization gets an isolated project index. Set these in your `.env` file or environment.

---

## 📝 Environment Configuration

Full list of environment variables (see [`.env.example`](.env.example)):

| Variable | Required | Description |
|----------|----------|-------------|
| `CODEATLAS_API_KEY` | ✅ | API key for MCP/REST authentication |
| `ORACLE_PASSWORD` | For memory | Oracle database password for persistent memory |
| `ORACLE_CONN_STRING` | For memory | Oracle database connection string |
| `NVIDIA_API_KEY` | Optional | NVIDIA embeddings API key |
| `GOOGLE_APPLICATION_CREDENTIALS` | Optional | Firebase service account JSON path |
| `ALLOWED_ORIGINS` | Optional | CORS origins (default: `localhost:5173,localhost:3000`) |
| `CODEATLAS_MULTI_TENANT` | Optional | Enable multi-tenant mode (`true`/`false`) |
| `CODEATLAS_PROJECTS_ROOT` | Optional | Projects root directory in multi-tenant mode |

---

## 🔄 How It Works

1. **Start the server** — `codeatlas-mcp` launches in stdio mode and connects to your AI editor via MCP.
2. **Auto-discovery** — The server asks your IDE for workspace roots, then scans for `.git` projects to index.
3. **AST Parsing** — Each project is parsed locally using specialized parsers for **JavaScript/TypeScript**, **Python**, and **PHP**, building a complete dependency graph in memory.
4. **Tool Execution** — Your AI assistant invokes MCP tools (search, diagram, analyze, scan) against the in-memory knowledge graph.
5. **Cloud Sync** — Computed metadata (entity names, relationships, business rules) syncs to your CodeAtlas Enterprise Server via HTTPS.
6. **Dreaming Memory** — Save and query persistent memories across AI conversations — patterns, mistakes, preferences, and knowledge that never fade.

---

## 📄 License

[MIT](LICENSE) © 2026 [giauphan](https://github.com/giauphan)

---

<div align="center">

**Built with** ❤️ **for the AI developer community**

⭐ **Star us on GitHub** — [github.com/giauphan/codeatlas-mcp-enterprise](https://github.com/giauphan/codeatlas-mcp-enterprise)

</div>
