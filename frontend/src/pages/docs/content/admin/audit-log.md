# Audit Log

A record of sensitive admin actions across your tenant: who did what, and when. Use it to answer "who rotated this secret" or "who published this agent" after the fact.

## What gets logged

Actions like creating, rotating, or deleting a [secret](/docs/admin/secrets), creating or deleting a [connector](/docs/admin/connectors), and publishing an [agent](/docs/admin/manage-agents). Each entry records the actor's email, the action (a fixed code like `secret.rotate` or `agent.publish`), the target type and ID, and a timestamp.

## Filtering

Narrow the list by **Actor** (pick a user from the dropdown) or by **Action** (the quick-filter chips below it). Combine both to answer something specific, for example "did this admin ever rotate a secret."

## Next step

For a live view of whether things are currently working, rather than a history of who changed what, see **[System Status](/docs/admin/system-status)**.
