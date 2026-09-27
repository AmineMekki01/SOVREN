# Agent Templates

Templates are a faster path to a working agent than building one from scratch. Each template is a ready-made configuration (model, system prompt, tools, and sometimes a workflow) for a common role like a finance assistant or an IT helpdesk bot. Deploying a template creates a real, editable agent, the same as one you build by hand from **[Agents](/docs/admin/manage-agents)**.

## Browsing templates

The page shows a grid of template cards, each with a name, description, and tags (for example `finance`, `it`, `support`). Click a card to open its preview.

## Previewing a template

The preview panel shows what the template actually includes before you deploy it:

- **Model**: the LLM the deployed agent will use.
- **Tools**: any tools the template attaches (see **[Tools](/docs/admin/tools)**).
- **Knowledge**: how many knowledge sources it expects to connect.
- **Workflows**: whether it comes with a workflow attached.
- Whether it enables **routing** or **orchestration** (see the Agent to Agent tab in **[Agents](/docs/admin/manage-agents)**).

## Dependencies

Some templates need something configured before they will work correctly. The preview calls this out directly:

- A template that includes the `create_jira_ticket` tool needs a Jira [Connector](/docs/admin/connectors) already set up for your tenant. If none exists, you get a warning, and the deployed agent's Jira tool will not work until you add one.
- A template for a **singleton agent type** (Deep Research, Legal, or Data Analysis, one instance of each per tenant) shows a warning if that agent type is already deployed, and locks the slug field so you cannot create a conflicting second copy.
- If the slug you typed already belongs to an existing agent, the form blocks deploying until you pick a different one.

## Deploying a template

1. Click a template card to open the preview.
2. Set the **Slug** (locked to a fixed value for singleton agent types), **Name**, and **Description**. These default to the template's own values but can be changed.
3. Click **Add Agent**. This creates the agent and redirects you to its configuration panel in **[Agents](/docs/admin/manage-agents)**, where you can adjust anything further before publishing.

## Next step

A deployed template is a draft like any other agent. Review it in **[Agents](/docs/admin/manage-agents)**, connect any knowledge it needs, then publish it.
