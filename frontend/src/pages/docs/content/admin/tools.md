# Tools

A tool is an action an agent can take beyond retrieving knowledge: running a Snowflake query, executing code, searching the web, creating a Jira ticket, and so on. This page is where you register and maintain tool definitions. You attach a tool to a specific agent from that agent's **Tools** tab, or call one directly from a [Workflow](/docs/admin/workflows) using a Tool node.

![The Tool Catalog, showing registered tools with their handler slug and read-only/writes-data status.](/docs-images/admin/tools/01-list.jpg)

## Create a tool

1. Go to **Tools** and click **New Tool**. This opens an inline editor, not a separate modal.
2. Fill in Slug, Name, Description, and pick a **Handler** from the dropdown. See the handler table below for what each one does.
3. Optionally set a free-text **Category** (used for grouping and search) and a **Read-only** checkbox. Read-only marks whether the tool can only read data or can also write or change something. This is shown to admins reviewing what an agent is capable of.

   ![The "New Tool" editor with Slug, Name, Description, and Handler filled in.](/docs-images/admin/tools/02-new-tool-form.jpg)

4. Click **Save Tool**.

## Handler types

The Handler you pick determines what the tool actually does when an agent calls it. This is the complete list:

| Handler | Name | What it does | Read-only | Extra configuration |
|---|---|---|---|---|
| `web_search` | Web search | Searches the web for current public information. | Yes | None. |
| `execute_code` | Execute analysis code | Runs isolated code for data analysis and charts, using the sandbox described in the platform's architecture. | Yes | None. |
| `snowflake_query` | Query Snowflake | Runs a live, read-only query against your Snowflake data. Only `SELECT` statements are allowed. | Yes | **Required**: pick a Snowflake-type [Connector](/docs/admin/connectors), and list the Allowed Tables (comma-separated) this tool is permitted to query. |
| `create_jira_ticket` | Create Jira ticket | Creates a Jira ticket for a reported issue. | No, this one writes data | None shown in this form. It automatically uses whichever Jira [Connector](/docs/admin/connectors) is configured for your tenant. |
| `get_my_jira_tickets` | List my Jira tickets | Lists the current user's Jira tickets. | Yes | Same automatic Jira connector as above. |
| `get_jira_ticket` | Look up Jira ticket | Looks up one specific Jira ticket belonging to the current user. | Yes | Same automatic Jira connector as above. |
| `send_email` | Send email | Sends one email to a recipient (`to`, `subject`, `body`, optional `to_name`). | No, this one sends mail | Optional: pick an SMTP-type [Connector](/docs/admin/connectors) to send from your own mail account. Empty means the platform mailer is used. See [Workflows](/docs/admin/workflows) for the approval-gated recipe. |
| `s3_list_objects` | List S3 objects | Lists objects inside the connector's bucket, optionally narrowed by `prefix` (capped at 500 keys, with a `truncated` flag). | Yes | **Required**: pick an S3-type [Connector](/docs/admin/connectors) configured with a bucket (and optional allowed prefixes). |
| `s3_get_object` | Read S3 object | Reads one object `key` as UTF-8 text (capped at 256 KB, flagged `truncated` when larger); binary objects return metadata only, never raw bytes into the conversation. | Yes | Same required S3 connector. Optional `max_chars` argument. |
| `s3_put_object` | Write S3 object | Writes text `content` (up to 1 MB) to an object `key`, with optional `content_type`. | No, this one writes data | Same required S3 connector. There is intentionally no delete tool. |

The three Jira handlers do not show a connector field in the form. This is different from `snowflake_query`, which requires you to pick one explicitly. If you have exactly one Jira connector set up, this is not a problem: the tool uses it automatically. If you ever need more than one Jira connection, register the second one as its own connector and be aware that all Jira tools currently resolve to a single connector per tenant, not a chosen one.

## Editing, searching, deleting

Tools render as a searchable card grid. Search matches name, slug, description, or category. The pencil icon reopens the editor pre-filled. The trash icon deletes after a confirmation prompt.

## Attaching a tool to an agent

This page only defines tools. It does not attach them to anything. To give an agent access to a tool, open that agent (see **[Agents](/docs/admin/manage-agents)**) and use its **Tools** tab, which has its own search-and-add picker over this catalog.

## Example: a scoped Snowflake tool

This is the most commonly configured tool type, because it needs real security scoping.

1. Create a Snowflake [Secret](/docs/admin/secrets) with credentials for a service user that has read access to the tables you want to expose.
2. Create a Snowflake [Connector](/docs/admin/connectors) using that secret, and set its own Role, Warehouse, Database, and Allowed Schemas.
3. On this page, click **New Tool**, name it something like `query-company-revenue`, and set Handler to `snowflake_query`.

   ![With Handler set to Query Snowflake, the extra Connector and Allowed Tables fields appear.](/docs-images/admin/tools/03-snowflake-handler-fields.jpg)

4. Pick the connector from step 2, and set Allowed Tables to exactly the tables this tool should be able to read, for example `REVENUE, REGIONS`. Leave out anything sensitive even if the connector's own permissions would technically allow it. This field is the last, most specific layer of access control.
5. Save, then attach the tool to an agent's Tools tab so it can actually be called.

The result is a tool an agent can use to answer real business questions from live data, without that agent (or the person prompting it) ever seeing a raw database credential, and without it being able to query anything outside the tables you listed.

## Example: a scoped S3 tool

The three `s3_*` handlers share the same pattern: the scope can live on the connector, on the tool, or both, and the tool only names keys inside the resolved scope.

1. Create an S3 [Secret](/docs/admin/secrets) with credentials. Tip: a read-only connection is simply a secret whose IAM policy has `s3:Get*`/`s3:List*` only. If someone later binds the write tool to it, AWS itself refuses with AccessDenied.
2. Create an S3 [Connector](/docs/admin/connectors) using that secret. Optionally set **Bucket** plus **Allowed prefixes** there, which then cap every tool bound to the connector. A credentials-only connector (for example one already used for chat uploads) works too: each tool then names its own bucket in the next step.
3. On this page, create one tool per operation you want to expose: `s3_list_objects`, `s3_get_object`, `s3_put_object`, each bound to that connector. The editor shows **Bucket** and **Allowed prefixes** fields; use them to narrow inside the connector's scope (or to set the scope when the connector pins none). A bucket that conflicts with a connector-pinned bucket is rejected at save. Every key must sit inside the resolved prefixes; `..`, absolute paths, and backslashes are rejected, and a listing prefix outside the allowed set returns `key_not_allowed` instead of leaking sibling names.

The workflow recipe: an Agent node drafts a report, a Tool node runs `s3_put_object` with `key` set to a literal or `{{input.name}}` and `content` mapped from the report output.

## Imported MCP tools

Tools with the `mcp_tool` handler are not created on this page. They come from an **[MCP connector](/docs/admin/connectors)** via its **Discover tools** action, where you select remote tools and acknowledge that they come from an untrusted server. Each imported tool is pinned to the connector, the exact remote tool name, and a hash of the schemas seen at import time.

On this page you can rename an imported tool, edit its description and category, or disable it with the **Enabled** toggle. The bound connector, remote name, and schema snapshot are immutable and are preserved when you edit. To re-scope the tool, delete it and re-import from the connector; if the server changed the schema, re-import returns a conflict so the change is reviewed rather than overwritten.

When an agent calls an imported MCP tool, the arguments are validated against the imported schema before anything is sent, and the result comes back as a JSON envelope (`ok` plus text content and optional `structured_content`). Binary image or audio results are omitted and reported as such. Tool errors and failures return `ok: false` with a stable error code, not a platform error.

## Next step

Once your tools exist, either build a **[Workflow](/docs/admin/workflows)** that uses them in a fixed sequence, or attach them directly to an **[Agent](/docs/admin/manage-agents)** for free-form use.
