# Users and Single Sign-On

## Inviting users

Go to **Users** and use the invite card at the top: enter an email and pick a role, then click **Invite**.

Roles are:
- **user**: chats with agents, no admin console access.
- **admin**: full admin console access.
- **ai_admin**: admin console access focused on agent and AI configuration.
- **analyst**: limited admin access, landing on Usage instead of Agents (analysts cannot see the Agents page).

The user table below shows every user's email, role (editable inline per row, except your own), and status: **Active**, **Deactivated**, **Invite Pending**, or **Invite Expired**. Pending invites get **Resend Invite** and **Cancel Invite** actions. Active users get a **Deactivate**/**Activate** toggle. You cannot deactivate yourself.

![The Users page: the invite card at top and the team member table with roles and status.](/docs-images/admin/users-and-sso/01-users-list.jpg)

## Single Sign-On

Go to **Single Sign-On** to configure one OIDC (OpenID Connect) identity provider for the tenant. This platform supports one generic OIDC configuration, not several providers side by side.

Fill in:
- **Provider Name**: any label you choose, for your own reference.
- **Client ID** and **Client Secret**: created when you register this platform as an application in your identity provider's admin console (Okta, Azure AD, Google Workspace, and so on). Leave the secret blank when editing to keep the current one.
- **Issuer URL**: given by your identity provider. This is specific to your organization's tenant in that provider. For Okta it looks like `https://your-tenant.okta.com`. For Azure AD it is the tenant-specific OpenID Connect endpoint shown on your app registration's Overview page. If you do not manage your identity provider yourself, ask whoever does for this value.
- **Enabled** checkbox.

Click **Test Connection** to verify the provider responds correctly before enabling it for real. This button is enabled once an Issuer URL is entered. Then click **Save**.

![The Single Sign-On configuration form (Provider Name, Client ID, Issuer URL, Enabled toggle).](/docs-images/admin/users-and-sso/02-sso-form.jpg)

## Next step

Once SSO is enabled, invited users can log in through your identity provider instead of a password. See the **[User Guide](/docs/user/getting-started)** for what a newly invited user sees.
