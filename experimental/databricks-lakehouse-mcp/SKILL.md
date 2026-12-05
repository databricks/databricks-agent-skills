---
name: databricks-lakehouse-mcp
description: "Discover, connect to, or recover the hosted Databricks Lakehouse MCP (system.ai.lakehouse), which provides tools for inspecting, editing, running, and reading results from Databricks notebooks. Use when the user asks to set up or troubleshoot the Lakehouse MCP, or needs it for notebook work in a Databricks workspace."
metadata:
  version: "0.2.0"
parent: databricks-core
---

# Databricks Lakehouse MCP

The hosted `system.ai.lakehouse` service provides tools for working with
Databricks notebooks. This skill covers discovering, connecting to, and
recovering that connection.

## Connect or recover

First use the client's tool discovery to look for configured or deferred
Lakehouse MCP tools. If they are available, the connection is already set up.
Otherwise, use the setup instructions shown for `system.ai.lakehouse` in the
user's Databricks workspace to configure and authenticate the connection in
Claude Code or Codex. Use the service's current setup instructions for connection
details; do not guess an endpoint or installer command.

If `system.ai.lakehouse` or its setup instructions are unavailable, or preview
access is denied, direct the user to their Databricks account representative to
establish availability and request access. Installing this skill does not grant
MCP access. Missing tools alone do not show whether the connection is
unconfigured or access is unavailable.

For an authentication error, follow the client's sign-in recovery. For an access
denial, use the relevant access-request path. For a network or service error,
guide retry or diagnosis. If the cause is unclear, keep it unknown. After
explaining a blocker, avoid repeating the same setup prompt on later turns;
continue through an existing supported path when appropriate for the request.

A working connection does not imply permission to edit a given notebook or
readiness to run compute; those surface as errors from the relevant operations.

Use `databricks-core` when CLI authentication or profile selection is needed.
