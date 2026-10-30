# Skills

A skill is a written procedure, a `skill.md` style set of instructions, that an agent can read and follow. This page manages the **shared skill library**: skills any agent can pull in. Each agent also has its own **Skills** tab (see **[Agents](/docs/admin/manage-agents)**) where you attach agent-specific skills or browse this shared library to reuse one.

Use a shared skill when more than one agent should follow the same procedure. Use an agent-specific skill when it only applies to that one agent.

## Creating a shared skill

1. Click **New Skill**.
2. Fill in **Name** and **Description**. The description is what an agent (and an admin browsing the library) sees before opening the full content, so make it specific enough to tell skills apart.
3. Write the **Content** in the `skill.md` style: a short instructions document, typically a title followed by numbered or bulleted steps.
4. Click **Save Skill**.

## Viewing, editing, deleting

Click a skill's card to open it and read its full content. From there, **Edit** reopens the same form pre-filled, and **Delete** removes it after a confirmation prompt (this also removes it from any agent currently using it).

A skill can be **disabled** without deleting it. A disabled skill stays in the library but agents stop using it, useful for temporarily pulling a skill out of rotation without losing its content.

## Next step

Attach a shared skill to an agent from that agent's **Skills** tab in **[Agents](/docs/admin/manage-agents)**.

## Importing a skill bundle

Choose **Import skill bundle** and upload `SKILL.md`, or a ZIP with `SKILL.md` at
its root and supporting text files such as `references/checklist.md`. The file
starts with YAML metadata:

```markdown
---
name: repository-checks
description: Apply the repository's existing acceptance checks.
---
Read references/checklist.md with read_skill, then follow the project test instructions.
```

Review the instructions, resource list and source before **Publish this revision**.
Names in imported bundles use lowercase words separated by hyphens. Archives are
limited to 512 KB, 64 files, 64 KB per file and 256 KB of text in total. Paths must
be relative; linked, encrypted and duplicate ZIP entries are rejected.

Only skill names/descriptions and revisions are advertised initially. The agent
loads the body with `read_skill` and a resource with `resource_path`, for example
`references/checklist.md`. Resources are stored in the library and served as text;
they are not automatically copied into a repository or executed. Existing command
approvals and repository permissions still apply.

## Revisions and rollback

The detail view shows revision history, provenance and resources. Importing another
bundle publishes a new revision. Restoring an old revision creates a new one and
retains the intervening history. A skill supports up to 100 revisions.

Assigned shared skills keep their pinned revision when the library changes. Choose
the assigned revision in **Agents → Skills**; publish the agent draft when required
to activate that assignment. Disabling a skill still revokes every assignment,
including older pinned revisions.

## Tool and MCP extensions

Use **Admin → Extensions** to assign staff-approved extension versions and bind
their handlers to existing enabled tools. Review the exact version and tool
permissions before confirming. Published agents receive draft changes.

Sovren staff curate versions under **Platform → Extensions**. Extensions can group
registered tools/MCP capabilities, deny handlers and record tool activity. Manifests
are immutable; changing one requires a new exact version. Revoking a version stops
runs that use it. Credentials stay in existing tenant connectors and secrets. These
extensions do not install executable npm or OpenCode plugins into the shared backend.
