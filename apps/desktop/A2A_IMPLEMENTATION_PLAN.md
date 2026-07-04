# A2A (Agent-to-Agent) Implementation Plan for CodeAtlas Ecosystem

> **Author:** Hermes Agent — Research + Architecture Plan  
> **Date:** 2026-06-26  
> **Target repo:** `codeatlas-ai` (codeatlas-ai v2.14.1, TypeScript, MCP + Express)

---

## 1. Research Summary

### 1.1 A2A Protocol (Google / Linux Foundation)

- **Spec:** https://a2a-protocol.org/latest/specification/
- **Repo:** https://github.com/a2aproject/A2A (Apache 2.0)
- **Transport:** JSON-RPC 2.0 over HTTP(S) + SSE + gRPC
- **Agent Card:** JSON served at `/.well-known/agent-card.json` — agent identity + capabilities + skills + endpoint URLs
- **Models:** AgentCard, Task, Message, Artifact, Skill, ExecutionEventBus

### 1.2 Official A2A JS SDK (TypeScript)

- **Package:** `@a2a-js/sdk` (npm, Apache 2.0)
- **Server side:** `AgentExecutor`, `DefaultRequestHandler`, `InMemoryTaskStore` | `agentCardHandler` / `jsonRpcHandler` / `restHandler` (Express)
- **Client side:** `ClientFactory.createFromUrl(url)` → auto-fetches Agent Card → typed client
- **Streaming:** SSE via `sendMessageStream()` returning `AsyncGenerator<ExecutionEvent>`

### 1.3 A2A ↔ MCP Bridge (community — key reference)

| Project | Lang | Purpose |
|---------|------|---------|
| [mizcausevic-dev/a2a-mcp-bridge](https://github.com/mizcausevic-dev/a2a-mcp-bridge) | TS/Node | **Bidirectional translator**: MCP `tools/list` ↔ A2A AgentCard skills. Pure metadata transform, no live traffic. |
| [vlefebvre21/a2a-mcp-bridge](https://github.com/vlefebvre21/a2a-mcp-bridge) | Python | **Live bus**: MCP tools for agent messaging (inbox/send/subscribe). SQLite-backed. Wake-up webhooks. Capability Registry. |

### 1.4 CodeAtlas Current Architecture (Baseline)

```
┌─────────────┐      MCP stdio       ┌──────────────────────────────────┐
│ AI Agent    │ ◄────────────────►   │  codeatlas-ai (index.ts)         │
│ (Hermes/    │                      │                                  │
│  Claude)    │                      │  ┌────────────────────────────┐  │
└─────────────┘                      │  │ MCP Server (mcpServer.ts)  │  │
                                     │  │   16 tools registered       │  │
                                     │  │   analyze, list_projects,   │  │
                                     │  │   search_entities, ...      │  │
                                     │  └────────────┬───────────────┘  │
                                     │               │                  │
                                     │  ┌────────────▼───────────────┐  │
                                     │  │ Express HTTP (httpServer.ts)│  │
                                     │  │   /api/projects            │  │
                                     │  │   /api/dreams/save         │  │
                                     │  │   /api/version             │  │
                                     │  └────────────┬───────────────┘  │
                                     │               │                  │
                                     └───────────────┼──────────────────┘
                                                     │
                                         ┌───────────▼───────────┐
                                         │   Oracle 26ai DB       │
                                         │   • Dreaming (vector)  │
                                         │   • System Memory      │
                                         │   • Knowledge Graph    │
                                         └───────────────────────┘
```

**Key insight:** CodeAtlas already has an Express HTTP server alongside its MCP server. The Express server is the **natural place** to mount A2A endpoints.

---

## 2. Architecture: A2A Layer for CodeAtlas

### 2.1 Goal

Add A2A protocol compliance to CodeAtlas so that:

1. **CodeAtlas is discoverable** as an A2A agent (Agent Card)  
2. **Other A2A agents can call CodeAtlas** for code analysis/debugging/memory  
3. **CodeAtlas can discover and delegate to other A2A agents** (future)  
4. **A2A ↔ MCP bridge**: existing 16 MCP tools auto-exposed as A2A Skills

### 2.2 Target Architecture

```
┌──────────────┐   MCP stdio    ┌────────────────────────────────────────┐
│  AI Agent    │ ◄───────────►  │  codeatlas-ai (v2.15.0+)              │
│  (Hermes)    │                │                                        │
└──────────────┘                │  ┌──────────────────────────────────┐  │
                                │  │ MCP Server (unchanged)           │  │
┌──────────────┐                │  │   16 tools — same as today       │  │
│  A2A Client  │   JSON-RPC     │  └──────────────────────────────────┘  │
│  (any agent) │ ◄───────────►  │                                        │
└──────────────┘                │  ┌──────────────────────────────────┐  │
                                │  │ A2A Server (NEW)                 │  │
                                │  │   /.well-known/agent-card.json   │  │
                                │  │   /a2a/jsonrpc                  │  │
                                │  │   /a2a/rest                     │  │
                                │  │   A2AAgentExecutor               │  │
                                │  │   MCP→A2A Skill Mapper           │  │
                                │  └──────────────────────────────────┘  │
                                │                                        │
                                │  ┌──────────────────────────────────┐  │
                                │  │ Express HTTP (extended)           │  │
                                │  │   /api/*        (existing)       │  │
                                │  │   /.well-known/agent-card.json   │  │
                                │  │   /a2a/jsonrpc  (new routes)     │  │
                                │  │   /a2a/rest                      │  │
                                │  └──────────────────────────────────┘  │
                                └────────────────────────────────────────┘
```

### 2.3 Design Decisions

| # | Decision | Rationale |
|---|----------|-----------|
| D1 | **Add A2A to existing Express server** | CodeAtlas already has Express. No new process/port needed. |
| D2 | **Use `@a2a-js/sdk` (official)** | TypeScript native, same ecosystem. Avoid reinventing JSON-RPC handshake. |
| D3 | **MCP tools → A2A Skills: auto-map** | 16 tools × manual mapping = fragile. Auto-derive from `server.tool()` registrations. |
| D4 | **Both JSON-RPC + REST transports** | JSON-RPC for A2A-native clients. REST for simple integration. |
| D5 | **Agent Card: dynamic per-tool** | Reflect actual runtime capabilities. Stay in sync with MCP tool changes. |
| D6 | **Task model: short-lived (sync wrap)** | CodeAtlas analysis is fast (<30s). For long tasks later, add push notifications. |
| D7 | **Auth: reuse CODEATLAS_API_KEY** | Same auth as HTTP API. No new credential surface. |
| D8 | **Phase 1: Server-only** | Start with CodeAtlas as A2A server. Client/delegate later. |

---

## 3. Implementation Plan

### Phase 1: A2A Server Foundation (4 files, ~3h)

**Files to create:**

| # | File | Purpose |
|---|------|---------|
| F1 | `src/presentation/a2a/agentCard.ts` | Auto-generate AgentCard from MCP tool registry |
| F2 | `src/presentation/a2a/a2aExecutor.ts` | A2A AgentExecutor: wraps MCP tool calls |
| F3 | `src/presentation/a2a/a2aRoutes.ts` | Express routes: `/.well-known/`, `/a2a/*` |
| F4 | `src/types/a2a.ts` | TypeScript types: A2A-specific interfaces |

**Files to modify:**

| # | File | Change |
|---|------|--------|
| M1 | `src/presentation/httpServer.ts` | Mount A2A routes on Express app |
| M2 | `src/presentation/mcpTools.ts` | Export tool registry (so agentCard can read it) |
| M3 | `package.json` | Add `@a2a-js/sdk` + `@a2a-js/sdk/server` + `@a2a-js/sdk/server/express` dependencies |

#### Step-by-step

**F1: Agent Card Generator** (`src/presentation/a2a/agentCard.ts`)

```typescript
// Auto-generate AgentCard from MCP tool registry
import { AgentCard } from "@a2a-js/sdk";

export interface MCPToolMeta {
  name: string;
  description: string;
  schema: object;
}

let toolRegistry: MCPToolMeta[] = [];

export function registerTool(meta: MCPToolMeta) {
  toolRegistry.push(meta);
}

export function buildAgentCard(baseUrl: string): AgentCard {
  const skills = toolRegistry.map(t => ({
    id: t.name,
    name: t.name,
    description: t.description.split("\n")[0],  // first line
    tags: ["mcp", "code-analysis"],
    inputModes: ["application/json"],
    outputModes: ["application/json"],
  }));

  return {
    name: "CodeAtlas AI",
    description: "AI-powered codebase intelligence — 16 tools for code analysis, dependency graph, architectural smells, vulnerability scanning, and semantic memory.",
    protocolVersion: "0.3.0",
    version: process.env.npm_package_version || "2.14.1",
    url: `${baseUrl}/a2a/jsonrpc`,
    skills,
    capabilities: {
      pushNotifications: false,
      streaming: false,
    },
    defaultInputModes: ["text", "application/json"],
    defaultOutputModes: ["text", "application/json"],
    additionalInterfaces: [
      { url: `${baseUrl}/a2a/jsonrpc`, transport: "JSONRPC" },
      { url: `${baseUrl}/a2a/rest`, transport: "HTTP+JSON" },
    ],
  };
}
```

**Requirement:** Every `server.tool(...)` call in `mcpTools.ts` must also call `registerTool({ name, description, schema })`. This is the "auto-map" pattern.

**F2: A2A Executor** (`src/presentation/a2a/a2aExecutor.ts`)

```typescript
import { 
  AgentExecutor, RequestContext, ExecutionEventBus 
} from "@a2a-js/sdk/server";
import { Message, Task, TaskArtifactUpdateEvent, TaskStatusUpdateEvent } from "@a2a-js/sdk";
import { v4 as uuidv4 } from "uuid";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";

export class CodeAtlasA2AExecutor implements AgentExecutor {
  constructor(private mcpServer: McpServer) {}

  async execute(ctx: RequestContext, bus: ExecutionEventBus): Promise<void> {
    const { taskId, contextId, userMessage } = ctx;
    
    // Extract text and tool name from user message
    const textPart = userMessage.parts.find(p => p.kind === "text");
    if (!textPart) return;

    const parsed = this.parseRequest(textPart.text);

    // Create task
    const task: Task = {
      kind: "task",
      id: taskId,
      contextId,
      status: { state: "submitted", timestamp: new Date().toISOString() },
      history: [userMessage],
    };
    bus.publish(task);

    // Execute MCP tool
    try {
      const result = await this.callMCPTool(parsed.toolName, parsed.params);
      
      const artifact: TaskArtifactUpdateEvent = {
        kind: "artifact-update",
        taskId, contextId,
        artifact: {
          artifactId: uuidv4(),
          name: `${parsed.toolName}-result.json`,
          parts: [{ kind: "text", text: JSON.stringify(result, null, 2) }],
        },
      };
      bus.publish(artifact);

      bus.publish({
        kind: "status-update", taskId, contextId,
        status: { state: "completed", timestamp: new Date().toISOString() },
        final: true,
      } as TaskStatusUpdateEvent);
    } catch (err: any) {
      bus.publish({
        kind: "status-update", taskId, contextId,
        status: { 
          state: "failed", 
          timestamp: new Date().toISOString(),
          message: { kind: "message", messageId: uuidv4(), role: "agent", 
            parts: [{ kind: "text", text: err.message }] } as any
        },
        final: true,
      } as TaskStatusUpdateEvent);
    }

    bus.finished();
  }

  cancelTask = async () => {};

  private parseRequest(text: string): { toolName: string; params: Record<string, any> } {
    // Try JSON parse first
    try {
      const obj = JSON.parse(text);
      if (obj.tool) return { toolName: obj.tool, params: obj.params || {} };
    } catch {}
    // Fallback: natural language → just return all tools list
    return { toolName: "list_projects", params: {} };
  }

  private async callMCPTool(name: string, params: Record<string, any>): Promise<any> {
    // Direct tool call via MCP server handle
    // MCP SDK v1.x: use server.handleRequest or internal tool map
    return { note: "MCP tool dispatch — implement per your MCP SDK version" };
  }
}
```

**F3: A2A Routes** (`src/presentation/a2a/a2aRoutes.ts`)

```typescript
import express from "express";
import { 
  DefaultRequestHandler, InMemoryTaskStore, 
  agentCardHandler, jsonRpcHandler, restHandler 
} from "@a2a-js/sdk/server/express";
import { UserBuilder } from "@a2a-js/sdk/server/express";
import { buildAgentCard } from "./agentCard";
import { CodeAtlasA2AExecutor } from "./a2aExecutor";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { AGENT_CARD_PATH } from "@a2a-js/sdk";

export function mountA2ARoutes(app: express.Express, mcpServer: McpServer, baseUrl: string) {
  const agentCard = buildAgentCard(baseUrl);
  const executor = new CodeAtlasA2AExecutor(mcpServer);
  const taskStore = new InMemoryTaskStore();

  const requestHandler = new DefaultRequestHandler(
    agentCard, taskStore, executor
  );

  // Agent Card at standard path: /.well-known/agent-card.json
  app.use(`/${AGENT_CARD_PATH}`, agentCardHandler({ 
    agentCardProvider: requestHandler 
  }));

  // JSON-RPC endpoint
  app.use("/a2a/jsonrpc", jsonRpcHandler({ 
    requestHandler, 
    userBuilder: UserBuilder.noAuthentication 
  }));

  // REST endpoint
  app.use("/a2a/rest", restHandler({ 
    requestHandler, 
    userBuilder: UserBuilder.noAuthentication 
  }));
}
```

**M1: Wire into HTTP Server** (`src/presentation/httpServer.ts`)

Add after existing routes:

```typescript
import { mountA2ARoutes } from "./a2a/a2aRoutes";

// ... existing Express setup ...

// Mount A2A routes
const baseUrl = `http://localhost:${port}`;
mountA2ARoutes(app, server, baseUrl);
```

**M2: Export tool registry** (`src/presentation/mcpTools.ts`)

At the top of `registerTools()`:

```typescript
import { registerTool } from "./a2a/agentCard";

export function registerTools(server: McpServer) {
  // Register each tool's metadata for A2A Agent Card
  registerTool({ name: "analyze", description: "Perform deep code analysis...", schema: {...} });
  // ... (auto-generated from each server.tool() call)
```

**M3: package.json**

```json
{
  "dependencies": {
    "@a2a-js/sdk": "^0.3.0",
    "uuid": "^11.1.1"  // already exists
  }
}
```

---

### Phase 2: A2A MCP Tools (CodeAtlas as A2A Client) — 5 files, ~4h

New MCP tools that let the CodeAtlas MCP server act as an A2A **client**:

| Tool | Parameters | Returns |
|------|-----------|---------|
| `a2a_discover_agents(capability?, status?)` | capability: string, status: string | AgentCard[] |
| `a2a_send_task(target_agent_url, tool_name, params)` | target URL, tool name, params JSON | task_id, status |
| `a2a_get_task_status(target_agent_url, task_id)` | URL + task ID | TaskStatus |
| `a2a_broadcast_context(project, key, value)` | project name, key, value | confirmation |

**Files to create:**

| # | File | Purpose |
|---|------|---------|
| F5 | `src/presentation/a2aTools.ts` | 4 new MCP tools for A2A client operations |
| F6 | `src/services/a2aClientService.ts` | A2A ClientFactory wrapper, agent card cache |

**Files to modify:**

| # | File | Change |
|---|------|--------|
| M4 | `src/presentation/mcpServer.ts` | Register A2A tools alongside existing tools |
| M5 | `src/services/dreamingService.ts` | Add `A2A_SHARED_CONTEXT` memory type |

**F5: A2A Client Tools** (`src/presentation/a2aTools.ts`)

```typescript
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { z } from "zod";
import { checkAuth, logActivity } from "../services/authService.js";
import { A2AClientService } from "../services/a2aClientService.js";

export function registerA2ATools(server: McpServer, clientService: A2AClientService) {
  
  server.tool(
    "a2a_discover_agents",
    "Discover A2A-compatible agents by capability. Returns agent cards with skills.",
    {
      capability: z.string().optional().describe("Filter by capability keyword (e.g. 'code_analysis')"),
      status: z.string().optional().describe("Filter by status: 'online', 'all'"),
    },
    async ({ capability, status }) => {
      const auth = await checkAuth();
      await logActivity(auth, "a2a_discover_agents", { capability, status });
      
      const agents = await clientService.discover({ capability, status: status || "online" });
      return { content: [{ type: "text" as const, text: JSON.stringify(agents, null, 2) }] };
    }
  );

  server.tool(
    "a2a_delegate_task",
    "Delegate a task to a remote A2A agent by URL.",
    {
      agent_url: z.string().describe("The A2A agent's base URL (auto-fetches Agent Card)"),
      tool_name: z.string().describe("Name of the skill/tool to invoke on the remote agent"),
      params: z.record(z.any()).optional().describe("Parameters to pass to the remote tool"),
    },
    async ({ agent_url, tool_name, params }) => {
      const auth = await checkAuth();
      await logActivity(auth, "a2a_delegate_task", { agent_url, tool_name });

      const result = await clientService.sendTask(agent_url, tool_name, params || {});
      return { content: [{ type: "text" as const, text: JSON.stringify(result, null, 2) }] };
    }
  );

  server.tool(
    "a2a_get_task_status",
    "Check the status of a task delegated to a remote A2A agent.",
    {
      agent_url: z.string().describe("The A2A agent's base URL"),
      task_id: z.string().describe("Task ID returned by a2a_delegate_task"),
    },
    async ({ agent_url, task_id }) => {
      const auth = await checkAuth();
      await logActivity(auth, "a2a_get_task_status", { agent_url, task_id });

      const status = await clientService.getTaskStatus(agent_url, task_id);
      return { content: [{ type: "text" as const, text: JSON.stringify(status, null, 2) }] };
    }
  );

  server.tool(
    "a2a_broadcast_context",
    "Share context/learnings via CodeAtlas Dreaming Memory so other agents can discover it.",
    {
      project: z.string().describe("Project name the context belongs to"),
      key: z.string().describe("Context key (e.g. 'auth-vuln-fix')"),
      value: z.string().describe("Context value (JSON-serializable)"),
      visibility: z.string().optional().describe("'team' or 'org' (default: 'team')"),
    },
    async ({ project, key, value, visibility }) => {
      const auth = await checkAuth();
      await logActivity(auth, "a2a_broadcast_context", { project, key });

      await clientService.shareContext(project, key, value, visibility || "team");
      return { content: [{ type: "text" as const, text: `Context shared: ${key} → ${project}` }] };
    }
  );
}
```

**F6: A2A Client Service** (`src/services/a2aClientService.ts`)

```typescript
import { ClientFactory } from "@a2a-js/sdk/client";
import { OracleDreamingService, DreamMemoryType } from "./dreamingService";
import { v4 as uuidv4 } from "uuid";

export class A2AClientService {
  private factory = new ClientFactory();
  private agentCache = new Map<string, any>(); // URL → client

  async discover(filter: { capability?: string; status?: string }): Promise<any[]> {
    // In Phase 2, query local registry (future: remote discovery)
    // For now, return empty — this grows in Phase 3
    return [];
  }

  async sendTask(agentUrl: string, toolName: string, params: Record<string, any>) {
    const client = await this.getClient(agentUrl);
    const result = await client.sendMessage({
      message: {
        messageId: uuidv4(),
        role: "user",
        parts: [{ 
          kind: "text", 
          text: JSON.stringify({ tool: toolName, params }) 
        }],
        kind: "message",
      },
    });
    return result;
  }

  async getTaskStatus(agentUrl: string, taskId: string) {
    const client = await this.getClient(agentUrl);
    return await client.getTask({ taskId });
  }

  async shareContext(project: string, key: string, value: string, visibility: string) {
    // Store in Oracle Dreaming Memory with type A2A_SHARED_CONTEXT
    await OracleDreamingService.saveDreamMemory(
      project,
      uuidv4(),
      "A2A_SHARED_CONTEXT" as DreamMemoryType,
      JSON.stringify({ key, value, visibility, timestamp: new Date().toISOString() }),
      5 // importance
    );
  }

  private async getClient(url: string) {
    if (!this.agentCache.has(url)) {
      const client = await this.factory.createFromUrl(url);
      this.agentCache.set(url, client);
    }
    return this.agentCache.get(url)!;
  }
}
```

---

### Phase 3: Agent Registry & Discovery — 3 files, ~2h

| # | File | Purpose |
|---|------|---------|
| F7 | `src/services/a2aRegistry.ts` | Agent registry: Oracle table + in-memory cache |
| F8 | `sql/a2a_registry.sql` | Oracle DDL for agent_registry table |
| F9 | `src/presentation/a2a/heartbeatRoutes.ts` | Heartbeat endpoint for agent liveness |

**Oracle table:**

```sql
CREATE TABLE agent_registry (
  agent_id      VARCHAR2(128) PRIMARY KEY,
  agent_url     VARCHAR2(512) NOT NULL,
  agent_card    CLOB,            -- full AgentCard JSON
  capabilities  CLOB,            -- JSON array of skill IDs
  status        VARCHAR2(16) DEFAULT 'online',
  last_heartbeat TIMESTAMP DEFAULT SYSTIMESTAMP,
  registered_at TIMESTAMP DEFAULT SYSTIMESTAMP
);

CREATE INDEX idx_agent_status ON agent_registry(status);
```

---

### Phase 4: A2A ↔ MCP Bridge for CodeAtlas — 2 files, ~2h

Generate Agent Card **directly from MCP tool metadata at runtime**:

```typescript
// In registerTools(mcpServer):
// 1. After each server.tool(...) call, auto-extract: name, description, zod schema
// 2. Store in toolRegistry array
// 3. buildAgentCard() reads toolRegistry → produces valid A2A AgentCard
```

**Mapping rules:**

| MCP Tool Field | → | A2A AgentCard Skill Field |
|---------------|---|--------------------------|
| `tool.name` | → | `skills[].id` + `skills[].name` |
| `tool.description` (first line) | → | `skills[].description` |
| Zod schema keys | → | `skills[].inputModes = ["application/json"]` |
| Return type (always JSON) | → | `skills[].outputModes = ["application/json"]` |
| Static tags | → | `skills[].tags = ["mcp", "code-analysis", "codeatlas"]` |

---

## 4. File Map Summary

```
src/
├── index.ts                            [M: add A2A heartbeat on startup]
├── presentation/
│   ├── httpServer.ts                   [M: mount A2A routes]
│   ├── mcpServer.ts                    [M: register A2A tools]
│   ├── mcpTools.ts                     [M: export tool registry]
│   ├── a2a/                            [NEW directory]
│   │   ├── agentCard.ts                [F1: AgentCard factory]
│   │   ├── a2aExecutor.ts              [F2: A2A AgentExecutor]
│   │   ├── a2aRoutes.ts               [F3: Express A2A routes]
│   │   ├── a2aTools.ts                [F5: 4 A2A MCP tools]
│   │   └── heartbeatRoutes.ts         [F9: /health for liveness]
├── services/
│   ├── a2aClientService.ts             [F6: A2A client wrapper]
│   ├── a2aRegistry.ts                  [F7: Oracle agent registry]
│   └── dreamingService.ts              [M: +A2A_SHARED_CONTEXT type]
├── types/
│   └── a2a.ts                          [F4: A2A TS types]
sql/
└── a2a_registry.sql                    [F8: Oracle DDL]
```

---

## 5. Dependencies

```bash
npm install @a2a-js/sdk @a2a-js/sdk/server @a2a-js/sdk/server/express
```

`uuid` already exists in deps. `express` already exists.

---

## 6. Verification Steps

After Phase 1:

```bash
# 1. Build
cd /home/ubuntu/codeatlas-ai
npm run build

# 2. Start server
node dist/src/index.js

# 3. Test Agent Card (curl)
curl http://localhost:3000/.well-known/agent-card.json | jq '.'

# 4. Test JSON-RPC (A2A client)
# Use @a2a-js/sdk client or curl POST:
curl -X POST http://localhost:3000/a2a/jsonrpc \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"tasks/send","params":{...},"id":1}'

# 5. Test MCP bridge (Agent Card matches tools)
# Compare: curl agent-card | jq '.skills[].id' vs MCP tools/list
```

After Phase 2:

```bash
# 6. Test A2A client tools via MCP
# hermes mcp test codeatlas → should show 20 tools (16 + 4 A2A)
```

---

## 7. Risk / Mitigation

| Risk | Mitigation |
|------|-----------|
| `@a2a-js/sdk` version churn (v0.3 → v1.0-alpha breaking) | Pin v0.3.0. Migrate to v1.0 when stable. |
| Express port conflict with existing HTTP server | Reuse same port. A2A routes mount on existing Express app. |
| MCP tool schemas are Zod, A2A needs JSON Schema | Auto-convert via `zod-to-json-schema` (or manual first-line) |
| Agent Executor blocks MCP event loop | Keep executor async. Task store per-request, short-lived. |
| `server.tool()` doesn't expose tool map for direct calling | Use MCP SDK's internal `server._registeredTools` or wrap in a Map at registration time. |

---

## 8. Estimated Effort

| Phase | Files | Effort |
|-------|-------|--------|
| Phase 1: A2A Server | 4 new + 3 mod | ~3h |
| Phase 2: A2A Client Tools | 2 new + 2 mod | ~4h |
| Phase 3: Registry + Discovery | 3 new | ~2h |
| Phase 4: A2A↔MCP Bridge | 1 mod | ~2h |
| **Total** | **9 new + 6 mod = 15 files** | **~11h** |
