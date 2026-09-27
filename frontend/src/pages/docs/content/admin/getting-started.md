# Getting started

This guide walks through setting up the platform, from an empty tenant to a working agent that end-users can chat with. Do the steps roughly in this order the first time:

1. **[Secrets](/docs/admin/secrets)**: store the credentials for the systems you want to connect (Notion token, AWS keys, Slack bot token, and so on).
2. **[Connectors](/docs/admin/connectors)**: turn a secret into a named, reusable connection (a specific Notion workspace, S3 account, Snowflake warehouse).
3. **[Knowledge Sources](/docs/admin/knowledge-sources)**: point at specific content through a connector (a Notion database, an S3 bucket, a Google Drive folder) and sync it so agents can retrieve from it.
4. **[Tools](/docs/admin/tools)**: register any actions agents should be able to take beyond retrieval, such as querying Snowflake, running code, searching the web, or creating Jira tickets.
5. **[Skills](/docs/admin/skills)** (optional): write shared, reusable procedures agents can follow, on top of what tools and knowledge already give them.
6. **[Workflows](/docs/admin/workflows)** (optional): build a multi-step procedure visually, for when an agent needs to follow a fixed sequence instead of reasoning freely.
7. **[LLM Models](/docs/admin/llm-models)**: pick the sovereignty profile (which models are allowed at all) and tracing mode for the tenant.
8. **[Agents](/docs/admin/manage-agents)**: create the agent itself. Pick a model, write its system prompt, attach the knowledge sources, tools, and workflow from the steps above, then publish it. Or skip straight to a working agent with **[Agent Templates](/docs/admin/agent-templates)**, a ready-made configuration for common roles that you can adjust afterward.
9. **[Users and Single Sign-On](/docs/admin/users-and-sso)**: invite your team and, if needed, configure SSO so they can log in with your identity provider.
10. **[Upload Settings](/docs/admin/upload-settings)**: turn on file uploads in chat and pick where uploaded files are stored.
11. **[Agent API Keys](/docs/admin/api-keys)** (optional): expose a published agent to external systems (Slack bot, CI pipeline, MCP client) via a per-agent API key.

These steps do not have to happen in this exact order, except one hard dependency: a **Secret** must exist before you can create a **Connector** of that type, and a **Connector** must exist before you can create a **Knowledge Source** or a Snowflake **Tool** that uses it.

Everything in this guide assumes you are looking at the admin console, the pages under the left-hand navigation once you click into "Admin" from the chat sidebar. See the [User Guide](/docs/user/getting-started) for how end-users interact with the agents you build here.

## Once you are live

Four pages track a running tenant rather than setting one up: **[Usage](/docs/admin/usage)** (credit cost), **[Analytics](/docs/admin/analytics)** (adoption and quality), **[System Status](/docs/admin/system-status)** (live sync and connector health), and **[Audit Log](/docs/admin/audit-log)** (who changed what). **[Notifications](/docs/admin/notifications)** sends announcements to your team, and **[Support](/docs/admin/support)** is where problems get reported and tracked.
