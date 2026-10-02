# Connectors

A connector turns a stored **[Secret](/docs/admin/secrets)** into a specific, named connection. For example, "our production Snowflake warehouse" or "the shared Notion workspace." Other parts of the platform (Knowledge Sources, Tools, Upload Settings) point at a connector by name.

![The Connectors list as a card grid, each showing its service icon, type, and linked secret name.](/docs-images/admin/connectors/01-list.jpg)

## Create a connector

1. Go to **Connectors** in the admin sidebar and click **Add Connector**.
2. Fill in Slug and Name, then pick a **Connector Type**: `notion`, `jira`, `s3`, `gdrive`, `slack`, `snowflake`, `smtp`, or `mcp`.
3. Pick a **Secret**. Only secrets matching the chosen connector type are shown. If none exist yet, create one first (see [Secrets](/docs/admin/secrets)). MCP connectors set to **No authentication** skip this step.

   ![The "New Connector" form with Slug, Name, and Connector Type set to Snowflake.](/docs-images/admin/connectors/02-add-form.jpg)

4. Some types need extra configuration. Here is where to find each value:
   - **Jira Project Key**: shown in Jira under Project Settings > Details. It is also the prefix on every issue in that project, for example `PROJ` in `PROJ-123`.
   - **Slack Team ID**: found in your Slack workspace settings, or in the URL when you are signed into Slack in a browser.
   - **Snowflake Role, Warehouse, Database, Schema**: these already exist in your Snowflake account. Find them in the Snowflake web UI under Admin and Databases. **Allowed Schemas** (required) and **Allowed Tables** (optional) cap what a `snowflake_query` [tool](/docs/admin/tools) is allowed to touch. **Max Rows** and **Query Timeout** are optional safety limits.
   - **SMTP Email**: no extra fields; the mail host, credentials, and sender address all live in the linked SMTP secret. Use it on a [Send email tool](/docs/admin/tools) to send from your own mail account in workflows.
   - **S3**: **Bucket** and **Allowed prefixes** (optional, comma-separated) scope what the `s3_*` [tools](/docs/admin/tools) may touch. A listing or key outside the allowed prefixes is rejected before S3 is ever called. Leave the fields empty for a connector used only for chat file uploads, which take their bucket from [Upload settings](/docs/admin/connectors) instead.
   - **MCP Server**: **Endpoint URL** for a remote MCP server reached over public HTTPS on port 443 using the Streamable HTTP transport, plus an **Enabled** checkbox and an **Authentication** selector. The endpoint must not contain credentials, a query string, or a fragment, and it must resolve to a public address. In the default **Bearer token** mode the token lives in the linked MCP secret, never in the URL or config, and is sent as the `Authorization` header on every request. **No authentication** mode is for servers meant to be public: no secret is linked, no credentials are sent, and the Authorization header is never added. Bearer mode never falls back to anonymous access when a secret is missing or invalid. Switching a connector from bearer to no authentication unlinks the secret; the secret record stays in the vault. Local stdio servers, private or internal endpoints, OAuth flows, and the legacy SSE transport are not supported in this first version.

   ![Snowflake-specific config fully filled: secret, role, warehouse, database, schema, allowed schemas/tables, and query limits.](/docs-images/admin/connectors/03-snowflake-fields.jpg)

5. Click **Save Connector**.

## Testing and editing

Each connector row has a test-connection button (plug icon). It pings the credential live and shows a pass or fail result inline. Use it after creating a connector, or any time you suspect a credential has expired. The pencil icon reopens the same form to edit the name or config. The secret and type are locked once set; create a new connector if you need to point at a different secret type.

![Clicking the test-connection icon on an existing connector shows a "Connected" result inline.](/docs-images/admin/connectors/04-test-connection.jpg)

## MCP servers and tool discovery

An MCP connector card has a **Discover tools** action. It opens a live, read-only listing of the tools the remote server currently advertises, each with its declared input schema. Remote descriptions and the "read-only" badge are hints supplied by the server and are not verified; treat them as informational only. Tools whose schemas use unsupported features (references, pattern rules) or exceed the size limits are listed but cannot be imported.

Select the tools you want, tick the acknowledgement, and import. Each selected tool becomes a catalog entry bound to this connector, its remote name, and a snapshot hash of its declared schemas. Importing is the authorization step: an imported tool only becomes callable once you attach it to an agent or select it in a workflow Tool node. If the server later changes a tool's schema, calls fail closed and re-import reports a conflict instead of silently replacing the tool. The schema you reviewed is pinned: if the server advertises different schemas between discovery and import, the import is refused, so refresh discovery and review the new listing before importing. Disabling the connector or deleting the tool prevents new calls (it does not recall an action the remote server is already executing).

For bearer connectors, restrict the permissions of the credential on the server side: a public network endpoint alone does not prove where your data is processed, and the platform cannot limit what a remote tool does with the arguments it receives. The same caution applies to unauthenticated servers, which are reachable by anyone. There is no per-call approval step; your import choices are the authorization.

## Deleting

Deleting a connector is blocked or warned against if other things still reference it. The delete confirmation lists anything depending on it, such as a Knowledge Source or the Upload Settings S3 destination. Repoint or remove those first.

## Next step

Use a connector to create a **[Knowledge Source](/docs/admin/knowledge-sources)** for retrieval, a **[Tool](/docs/admin/tools)** for Snowflake queries, or set it as the destination in **[Upload Settings](/docs/admin/upload-settings)**.
