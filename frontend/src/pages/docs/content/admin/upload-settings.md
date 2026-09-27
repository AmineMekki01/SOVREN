# Upload Settings

This page controls whether end-users can attach files to a chat message, and where those files are stored. It is one global setting per tenant, not per-agent, though an agent can still individually disable uploads for itself in its own Knowledge tab. See [Agents](/docs/admin/manage-agents).

## Prerequisites

Uploads need somewhere to land. Before configuring this page, create an S3-type [Secret](/docs/admin/secrets) and a matching S3 [Connector](/docs/admin/connectors).

## Configure

1. Go to **Upload Settings**.
2. Toggle **Enable Uploads** on.
3. Under **S3 Destination**, pick the S3 connector to use. Only S3-type connectors are listed; you are warned if none exist yet. Set a Bucket name and Base Prefix.
4. Under **Policy**, set:
   - **Retention Days** (0 to 365; 0 means keep uploaded files forever)
   - **Max File Size MB** (1 to 500)
   - **Encryption**: `SSE-S3 (AES256)` or `SSE-KMS`
5. Click **Save Settings**.

![The full Upload Settings form: Enable toggle, S3 Destination, and Policy fields.](/docs-images/admin/upload-settings/01-settings-form.jpg)

## Next step

Once enabled, end-users see a paperclip icon in the message composer. See **[Uploading Files](/docs/user/uploading-files)** in the User Guide. Uploads only appear for agents where the agent's own Knowledge tab has not disabled them.
