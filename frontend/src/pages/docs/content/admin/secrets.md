# Secrets

A secret stores the credentials a **Connector** needs to authenticate with an external system. You create a secret once, then reference it from one or more connectors. The credential value itself is never shown again after saving.

![The Secrets list, showing each secret's type badge and how many connectors use it.](/docs-images/admin/secrets/01-list.jpg)

## Create a secret

1. Go to **Secrets** in the admin sidebar and click **Add Secret**.
2. Fill in:
   - **Slug** and **Name**: how you will identify this secret elsewhere.
   - **Secret Type**: one of `jira`, `s3`, `notion`, `gdrive`, `slack`, `snowflake`, `smtp`, or `custom`. This determines which credential fields appear next.

   ![The "New Secret" form with Slug, Name, and Secret Type filled in (S3 selected).](/docs-images/admin/secrets/02-add-form-type.jpg)

3. Fill in the type-specific fields. See the table below for where to find each value.

   ![S3-specific credential fields, filled with placeholder values.](/docs-images/admin/secrets/03-add-form-s3-fields.jpg)

4. Click **Save Secret**.

## Where to find each credential

| Type | Fields | Where to find it |
|---|---|---|
| Jira | Base URL, Account Email, API Token | Base URL is your Jira Cloud site address, for example `https://yourcompany.atlassian.net`. Create the API Token at `id.atlassian.com`, under Account Settings > Security > API tokens. |
| S3 | Access Key ID, Secret Access Key, Region *(optional)*, Endpoint URL *(optional)* | Create the Access Key ID and Secret Access Key in the AWS IAM Console, under Users > Security credentials > Create access key. Region is the AWS region your bucket is in, for example `us-east-1`. Only set Endpoint URL if you are using S3-compatible storage that is not AWS, such as MinIO. |
| Notion | Integration Token | Create an integration at `notion.so/my-integrations`, then copy the Internal Integration Secret. Notion also requires you to share each database or page with that integration before it can read it. |
| Google Drive | Service Account JSON, Delegated User *(optional)* | Create the service account key in Google Cloud Console, under IAM & Admin > Service Accounts > Keys > Add key > JSON. Delegated User is only needed for domain-wide delegation to a specific user's files. |
| Slack | Bot Token, Signing Secret | Both come from your Slack app's settings at `api.slack.com/apps`. Bot Token is under OAuth & Permissions (it starts with `xoxb-`). Signing Secret is on the Basic Information page, under App Credentials. |
| Snowflake | Account Identifier, Service User, RSA Private Key (PEM), Private Key Passphrase *(optional)* | Account Identifier is shown in the Snowflake web UI under Admin > Accounts, or it is part of your Snowflake account URL. Service User is a dedicated Snowflake user created for this integration, not a personal login. The RSA Private Key is generated for key-pair authentication and registered to that user in Snowflake. |
| SMTP Email | SMTP Host, Port *(optional, default 587)*, Username *(optional)*, Password *(optional)*, Sender Address, Sender Name *(optional)* | The hostname and credentials of your mail server, for example `smtp.gmail.com` or your provider's submission host. For Gmail, the Username is the full address and the Password must be an **app password** created under Google Account > Security, not the account password. Port `465` uses SSL, other ports upgrade with STARTTLS. Username and Password can stay empty only for IP-authenticated relays. |
| Custom | Freeform key/value rows | Click **Add Field** for each key/value pair. Use this for any system without a built-in type above. |

## Editing and reuse

Each secret in the list shows how many connectors currently use it. Click the pencil icon to edit. Non-sensitive fields (name, region, etc.) reload into the form, but sensitive fields show a "leave blank to keep" placeholder instead of the real value, so you only need to re-enter a credential if you are actually rotating it.

![A secret row showing "used by 1 connector," confirming reuse across connectors.](/docs-images/admin/secrets/04-list-used-by.jpg)

## Deleting

The trash icon deletes a secret after a confirmation prompt. Delete a secret only after removing or repointing any connectors that use it. Check the "used by N connectors" count first.

## Next step

Once you have a secret, create a matching **[Connector](/docs/admin/connectors)** that uses it.
