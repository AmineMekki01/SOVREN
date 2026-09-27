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
