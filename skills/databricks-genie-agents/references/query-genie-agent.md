# Query Genie Agent

Reference for querying a specific Genie Agent via the Conversation API and authoring queries against Metric View data sources.

## Conversation API

> **Scope:** use this to query **one specific Genie Agent** — typically to validate an Agent
> after creating or editing it, or to lean on its curated business logic and certified queries.
> For general natural-language data questions or finding data across your workspace, don't use
> this — route to the **[databricks-data-discovery](../../databricks-data-discovery/SKILL.md) (skill `databricks-data-discovery`)**
> skill (Genie One) instead.

Ask questions via three CLI primitives: `start-conversation`, `create-message` (follow-ups), and `get-message` (state + SQL + text). `--no-wait` returns immediately with `{conversation_id, message_id}`; poll `get-message` until `.status` is `COMPLETED`, `FAILED`, or `CANCELLED`. Intermediate states: `SUBMITTED`, `FILTERING_CONTEXT`, `ASKING_AI`, `EXECUTING_QUERY`.

```bash
# Start a new conversation (async — get IDs back immediately)
databricks genie start-conversation --no-wait SPACE_ID "What were total sales last month?"
# → {"conversation_id": "...", "message_id": "..."}

# Poll state
databricks genie get-message SPACE_ID CONV_ID MSG_ID | jq '{status, error}'

# When COMPLETED, pull the generated SQL and any text reply
databricks genie get-message SPACE_ID CONV_ID MSG_ID \
  | jq '.attachments[] | {sql: .query.query, description: .query.description, text: .text.content}'

# Fetch the query result rows (columns + data_array)
databricks genie get-message-attachment-query-result SPACE_ID CONV_ID MSG_ID ATTACHMENT_ID \
  | jq '{columns: .statement_response.manifest.schema.columns | map({name, type: .type_name}),
         rows: .statement_response.result.data_array}'

# Follow-up in the same conversation (Genie remembers context)
databricks genie create-message --no-wait SPACE_ID CONV_ID "Break that down by region"
```

Start a new conversation for unrelated topics. Use `create-message` (same `CONV_ID`) only for follow-ups on the same topic.

On `FAILED`, `get-message` populates `.error.error` with the underlying error string (e.g. `[INSUFFICIENT_PERMISSIONS] ...`) and `.error.type` (e.g. `SQL_EXECUTION_EXCEPTION`). Attachments may still include `suggested_questions` even when the primary query failed.

If Genie asks for clarification instead of returning results, `.attachments[].text.content` will contain the clarifying question — rephrase with more specifics and call `create-message` again in the same conversation.

Expected response time: simple aggregations ~30s, complex joins ~60–120s, large scans 120s+.

## Agent Mode API

> **Canonical reference:** https://docs.databricks.com/api/genie/v1/agent-mode-create-response — fetch this when the request format below stops working; the doc has the authoritative schema and current examples.
> **Status:** generally available (since August 2026); only `execution_mode: "FLASH"` is Beta. A 404 `FEATURE_DISABLED` means the workspace is not enrolled or its preview toggle is off, or `FLASH` isn't available in the workspace.

The Agent mode API streams the full agent response — reasoning plan, SQL executions, and synthesized final answer — as Server-Sent Events. Use it when you need more than a generated SQL statement: synthesis validation, multi-step analysis, and Agent-mode benchmark assessment.

### When to use Agent mode vs Conversation API

| Use case | API to use |
|----------|-----------|
| **Document questions** (Agent has a volume) | Agent mode API: the Conversation API ignores volumes |
| Validate synthesis, multi-step analysis, or hard benchmark questions | Agent mode API — see below |
| Simple conversational follow-ups, quick SQL validation | Conversation API (`start-conversation` / `get-message`) — see above |
| Native benchmark scoring (Chat mode only) | `genie-create-eval-run` — does **not** support Agent mode |

### Setup

```bash
pip install databricks-openai databricks-sdk
```

```python
from databricks.sdk import WorkspaceClient
from databricks_openai import DatabricksOpenAI

SPACE_ID = "<32-hex-space-id>"
w = WorkspaceClient(profile="<PROFILE>")
host = w.config.host if w.config.host.startswith("http") else f"https://{w.config.host}"

client = DatabricksOpenAI(workspace_client=w)
client.base_url = f"{host}/api/2.0/genie/agents/{SPACE_ID}"
```

Auth resolves from the profile — no manual token handling needed.

### Event types

| Event type | What it contains |
|-----------|-----------------|
| `response.created` | `conversation_id` — save this for follow-ups |
| `reasoning` | Agent's reasoning step / investigation plan |
| `function_call` | Tool call: `execute_sql` (`arguments.sql`) or `search_context_files` (document search) |
| `function_call_output` | Query result as a markdown table |
| `message` | Final synthesized answer (`content[].text`) |
| `mcp_call` | MCP connector tool call: `server_label`, `name`, `arguments`, `status` (the connector's output is not returned) |
| `elicitation` | Prompt waiting for the caller: `id` (`ga_el_…`, the value the answer sends), `elicitation_type` `tool_call_approval` or `oauth_login`, and `message`; a tool approval adds `server_label`, `name` and `arguments`, a sign-in prompt adds `url` |
| `response.completed` | Terminal success: full `response` object |
| `response.incomplete` | Terminal pause: the turn waits for the caller (`response.status` is `incomplete`); see [tool approvals](#mcp-tool-approvals-and-sign-in-prompts) |
| `response.failed` | Terminal failure: `response.error` |

### Extract the final answer

```python
import json

stream = client.responses.create(
    model="genie-agent",
    input=[{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Your question here"}]}],
    stream=True,
)
for event in stream:
    if event.type in ("response.completed", "response.incomplete"):
        for item in event.response.output:
            if item.type == "message":
                print(item.content[0].text)
            elif item.type == "elicitation":  # a prompt for the user; the answer sends its id
                detail = getattr(item, "arguments", None) or getattr(item, "url", None)
                print(f"{item.elicitation_type} {item.id}: {item.message} {detail or ''}")
```

To continue an existing conversation, pass `extra_body={"conversation_id": conversation_id}` to `create`. A `response.incomplete` turn is waiting on a tool approval: get the user's decision and send it as below before sending another question. A sign-in prompt instead ends a `response.completed` turn; show the user its `url`.

### Extract SQL queries executed

```python
for event in stream:
    if event.type == "response.output_item.done" and event.item.type == "function_call":
        sql = json.loads(event.item.arguments).get("sql")
        if sql:
            print(sql)
```

### MCP tool approvals and sign-in prompts

With MCP connectors attached, each connector tool call is an `mcp_call` output item. Read-only tools run right away; other tools wait for approval unless the conversation already approved them with `scope: "session"`. A request from a service principal runs without the Agent's MCP connectors.

- **Tool approval** (`elicitation_type: "tool_call_approval"`): the turn ends with `response.incomplete`, and a new user message is rejected (400 `INVALID_PARAMETER_VALUE`) until you answer every pending approval of that turn in one request.
- **Sign-in** (`oauth_login`): the prompt is the last item of a turn that ends with `response.completed`. Open its `url` to sign in, then send the question again or answer the prompt with `accept`.

An approval lets the tool act in the user's name (for example, send a Slack message or update a Jira issue). Show the user the prompt's `message` and `arguments` and send their decision: don't accept for them, and use `scope: "session"` only when they ask for it.

To answer, send the same `conversation_id` with `elicitation_response` items as the `input`, in place of a user message (only the conversation owner can answer):

```json
{"conversation_id": "<conversation-id>",
 "input": [{"type": "elicitation_response", "elicitation_id": "ga_el_<id>", "action": "accept", "scope": "once"}]}
```

`action` is `accept`, `decline` or `cancel` (handled as `decline`). `scope` is required with `accept` on a tool approval: `once` approves this call, `session` approves the tool for the rest of the conversation; sign-in answers take no `scope`. Answer tool approvals and sign-in prompts in separate requests.

### Documents & raw HTTP

Document answers come back in the final `message` as markdown with `[n](url)` citations, url = `…/explore/data/volumes/<cat>/<sch>/<vol>?o=<workspace-id>&filePreviewPath=<file>.pdf` (SQL results cite the Genie chat instead). A mixed question runs `execute_sql` + `search_context_files` in one turn. `response.failed` with `error.code = "volume_content_search_failed"` means indexing isn't done yet; retry later ([create-genie-agent.md § Documents](create-genie-agent.md#documents-uc-volumes)).

No CLI/SDK command creates a response yet; use the client above or raw HTTP (SSE):

```bash
curl -sN -X POST "$HOST/api/2.0/genie/agents/$SPACE_ID/responses" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -H "Accept: text/event-stream" \
  -d '{"input":[{"type":"message","role":"user","content":[{"type":"input_text","text":"What is the defective-item return window?"}]}]}'
# optional body fields: "conversation_id" (follow-up), "enable_viz": true,
# "execution_mode": "STANDARD"|"FLASH" (new conversations only; changing it on a follow-up is BAD_REQUEST, and FLASH errors where not enabled)
```

Events: `response.created` → `response.output_item.added/updated/done` → `response.completed` | `response.incomplete` (waiting for the caller) | `response.failed`; `response.conversation_id` continues the thread, and `response.created` carries the conversation and response ids needed to cancel. 30-min server timeout. Disconnecting does **not** cancel; use `databricks genie genie-cancel-response SPACE_ID CONVERSATION_ID RESPONSE_ID`.

### Agent-mode benchmark evaluation loop

```python
QUESTIONS = [
    "Which city is best for outdoor activities?",
    "What makes Baghdad the hottest city?",
]

for q in QUESTIONS:
    print(f"=== {q} ===")
    stream = client.responses.create(
        model="genie-agent",
        input=[{"type": "message", "role": "user", "content": [{"type": "input_text", "text": q}]}],
        stream=True,
    )
    for event in stream:
        if event.type not in ("response.completed", "response.incomplete"):
            continue
        prompts = [i.elicitation_type for i in event.response.output if i.type == "elicitation"]
        if event.type == "response.incomplete" or prompts:
            # Waiting on a tool approval or a sign-in: the text so far is not an answer to score.
            print(f"NOT SCORED: waiting for {', '.join(prompts) or 'the caller'}")
            continue
        for item in event.response.output:
            if item.type == "message":
                print(item.content[0].text)
    print()
```

## Querying Metric Views

If a Genie Agent's data source is a **metric view** (not a plain table), Genie's SQL — and any `example_question_sqls` / `text_instructions` you author — must follow the `MEASURE()` query rules, or you'll hit `MISSING_AGGREGATION` errors and degraded answers. Key rules:

- **Never** reference a non-grouped dimension inside a `CASE` that also calls `MEASURE()` — put that dimension in `GROUP BY ALL` in a CTE, then aggregate in the outer query.
- Use a pre-built blended measure (e.g. `MEASURE(blended_spread)`) instead of reconstructing per-dimension branching with `CASE WHEN`.
- **Never** put a measure column in `WHERE` or `GROUP BY` — measures are only valid via `MEASURE()` in `SELECT`. Filter NULL/unwanted results with `HAVING` or an outer query/CTE.

See [databricks-metric-views/query-patterns.md](../../databricks-metric-views/references/query-patterns.md) (skill `databricks-metric-views`, file `references/query-patterns.md`) for full rules and examples.
