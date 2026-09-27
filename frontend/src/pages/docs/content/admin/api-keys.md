# Agent API Keys

An agent API key lets an external system call one of your published agents directly, without going through the chat UI. Use it to expose an agent to a Slack bot, a CI pipeline, an internal tool, or an MCP-aware LLM client like Claude Desktop or Cursor.

Each key is scoped to exactly one agent. A key for the HR agent cannot invoke the Finance agent. Keys belong to your tenant only; no other tenant can see or use them.

![The Agent API Keys list, showing each key's name, agent, last-used date, and revoke/delete actions.](/docs-images/admin/api-keys/01-list.jpg)

## Create a key

1. Go to **API Keys** in the admin sidebar (under **Integrations**) and click **Add Key**.
2. Pick a **published** agent from the dropdown. Only published agents appear; if the one you want is missing, publish it first from **[Agents](/docs/admin/manage-agents)**.
3. Give the key a **label** that describes where it will be used, for example `Slack bot` or `CI pipeline`.
4. Click **Create Key**.

The key is shown **once**, prefixed with `sovren_sk_`. Copy it immediately. You will not be able to see it again; only a hash is stored.

![The one-time key banner with the plaintext key and a copy button.](/docs-images/admin/api-keys/02-key-created.jpg)

## Using the key

Send the key as a Bearer token in the `Authorization` header. Three endpoints accept it:

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/gateway/agents` | List the agent this key can invoke |
| `POST` | `/api/gateway/agents/{slug}/invoke` | Invoke the agent, get the full response back |
| `POST` | `/api/gateway/agents/{slug}/stream` | Invoke the agent, stream the response via SSE |

### Non-streaming invocation

```bash
curl -X POST https://your-platform.example.com/api/gateway/agents/hr_specialist-1/invoke \
  -H "Authorization: Bearer sovren_sk_..." \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the remote work policy?"}'
```

Response:

```json
{
  "conversation_id": "abc-123",
  "message_id": "def-456",
  "content": "The remote work policy allows...\n\n**Sources:**\n1. [Remote Work Policy.pdf](https://...)",
  "agent": "hr_specialist-1",
  "sources": [
    { "rank": 1, "title": "Remote Work Policy.pdf", "url": "https://s3.../raw", "id": "...", "download_url": "/api/knowledge/documents/.../download" }
  ]
}
```

Each source carries two links: `url` is the raw object address (often a private S3 path that won't open in a browser), and `download_url` resolves to a short-lived presigned link that actually opens or downloads the file. Call it with the same Bearer key; it returns `{ "url": "...", "filename": "...", "content_type": "..." }` (or `?redirect=1` for a direct 307 to the file).

### Streaming invocation (SSE)

```bash
curl -N -X POST https://your-platform.example.com/api/gateway/agents/hr_specialist-1/stream \
  -H "Authorization: Bearer sovren_sk_..." \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the remote work policy?"}'
```

The response is an SSE stream of `token` events (each carrying a text delta), optional `sources` events, and a final `done` event.

## Multi-turn conversations

The invoke and stream endpoints accept an optional `conversation_id` in the request body.

- **Omit it** to start a new conversation. The response includes a `conversation_id` you can reuse.
- **Include it** to continue in the same conversation. The agent sees the full prior message history, same as a user would in the chat UI.

```bash
# Turn 1 — start fresh
curl -X POST .../invoke \
  -H "Authorization: Bearer sovren_sk_..." \
  -d '{"message":"Hi, my name is Amine"}'
# → {"conversation_id": "abc-123", "content": "Hello Amine!", ...}

# Turn 2 — continue the same conversation
curl -X POST .../invoke \
  -H "Authorization: Bearer sovren_sk_..." \
  -d '{"conversation_id": "abc-123", "message": "What is my name?"}'
# → {"conversation_id": "abc-123", "content": "Your name is Amine.", ...}
```

The agent's long-term memory is **disabled** for API-key calls: the agent does not retrieve or store memories across separate conversations. Conversation history within a single `conversation_id` works normally.

## MCP (Model Context Protocol)

The same key also exposes the agent as an MCP tool, so an MCP-aware client like Claude Desktop or Cursor can call it directly.

Add this to your MCP client config:

```json
{
  "mcpServers": {
    "sovren-hr": {
      "url": "https://your-platform.example.com/api/gateway/mcp"
    }
  }
}
```

Configure the client to send this header with every MCP request:

```text
Authorization: Bearer sovren_sk_...
```

Keys are accepted only in the `Authorization` header. Do not place a key in a URL: query-string keys are rejected because URLs can be retained in browser history, proxy logs, monitoring, and support captures.

The MCP server implements `initialize`, `ping`, `tools/list`, and `tools/call`. Each key exposes exactly one tool, its scoped agent, with a single `message` string argument.

## Revoking and deleting

- **Revoke** (ban icon) stops the key from working immediately. The key stays in the list with a "Revoked" badge so you have an audit trail. This is the right choice if the key may have leaked.
- **Delete** (trash icon) removes the key permanently. Use this only when you are sure you no longer need any record of it.

A revoked key cannot be reactivated. If you need a working key again, create a new one.

## Security notes

- The plaintext key is shown only at creation. Only a SHA-256 hash is stored.
- A key is scoped to one agent and one tenant. It cannot invoke other agents or access other tenants.
- Revocation takes effect immediately; the next request with that key is rejected.
- Keys do not require a user JWT. The key itself is the credential, so it works from machines and services with no browser session.
- Treat keys like passwords. Store them in a secrets manager, not in source control.
