# Connectors

A connector turns a stored **[Secret](/docs/admin/secrets)** into a specific, named connection. For example, "our production Snowflake warehouse" or "the shared Notion workspace." Other parts of the platform (Knowledge Sources, Tools, Upload Settings) point at a connector by name.

![The Connectors list as a card grid, each showing its service icon, type, and linked secret name.](/docs-images/admin/connectors/01-list.jpg)

## Create a connector

1. Go to **Connectors** in the admin sidebar and click **Add Connector**.
2. Fill in Slug and Name, then pick a **Connector Type**: `notion`, `jira`, `s3`, `gdrive`, `slack`, `snowflake`, or `smtp`.
3. Pick a **Secret**. Only secrets matching the chosen connector type are shown. If none exist yet, create one first (see [Secrets](/docs/admin/secrets)).

   ![The "New Connector" form with Slug, Name, and Connector Type set to Snowflake.](/docs-images/admin/connectors/02-add-form.jpg)

4. Some types need extra configuration. Here is where to find each value:
   - **Jira Project Key**: shown in Jira under Project Settings > Details. It is also the prefix on every issue in that project, for example `PROJ` in `PROJ-123`.
   - **Slack Team ID**: found in your Slack workspace settings, or in the URL when you are signed into Slack in a browser.
   - **Snowflake Role, Warehouse, Database, Schema**: these already exist in your Snowflake account. Find them in the Snowflake web UI under Admin and Databases. **Allowed Schemas** (required) and **Allowed Tables** (optional) cap what a `snowflake_query` [tool](/docs/admin/tools) is allowed to touch. **Max Rows** and **Query Timeout** are optional safety limits.
   - **SMTP Email**: no extra fields; the mail host, credentials, and sender address all live in the linked SMTP secret. Use it on a [Send email tool](/docs/admin/tools) to send from your own mail account in workflows.
   - **S3**: **Bucket** and **Allowed prefixes** (optional, comma-separated) scope what the `s3_*` [tools](/docs/admin/tools) may touch. A listing or key outside the allowed prefixes is rejected before S3 is ever called. Leave the fields empty for a connector used only for chat file uploads, which take their bucket from [Upload settings](/docs/admin/connectors) instead.

   ![Snowflake-specific config fully filled: secret, role, warehouse, database, schema, allowed schemas/tables, and query limits.](/docs-images/admin/connectors/03-snowflake-fields.jpg)

5. Click **Save Connector**.

## Testing and editing

Each connector row has a test-connection button (plug icon). It pings the credential live and shows a pass or fail result inline. Use it after creating a connector, or any time you suspect a credential has expired. The pencil icon reopens the same form to edit the name or config. The secret and type are locked once set; create a new connector if you need to point at a different secret type.

![Clicking the test-connection icon on an existing connector shows a "Connected" result inline.](/docs-images/admin/connectors/04-test-connection.jpg)

## Deleting

Deleting a connector is blocked or warned against if other things still reference it. The delete confirmation lists anything depending on it, such as a Knowledge Source or the Upload Settings S3 destination. Repoint or remove those first.

## Next step

Use a connector to create a **[Knowledge Source](/docs/admin/knowledge-sources)** for retrieval, a **[Tool](/docs/admin/tools)** for Snowflake queries, or set it as the destination in **[Upload Settings](/docs/admin/upload-settings)**.
