# LLM Models

This page controls tenant-wide model policy: which models are allowed at all, and how conversations are traced. It is not where you pick a specific agent's model. That happens individually when you create or edit an [agent](/docs/admin/agents).

## Settings tab

- **Sovereignty Profile**: choose between `eu_sovereign` (strictest data-residency guarantee) and `frontier_eu_resident` (broader model access, still EU-resident). Each option shows exactly which models it makes available. Choosing `frontier_eu_resident` reveals an extra checkbox to also include the sovereign model set on top.
- **Embedding model**: shown read-only for reference (which model and dimensionality is used for retrieval embeddings). It is not configurable from here.

![The Settings tab: Sovereignty Profile options (EU Sovereign vs. Frontier EU-resident) and the read-only embedding model info box.](/docs-images/admin/llm-models/01-settings-tab.jpg)

- **Trace Capture**: controls how much of a conversation gets recorded in the observability and tracing stack. Options are `full`, `masked` (redacts sensitive content), or `off`. `full` is the default.

Click **Save Settings** to apply changes.

## Guide tab

A read-only reference table of every model available to the tenant: jurisdiction, context window, max output, and credit cost at each reasoning depth (Quick, Mid, Deep; see the [User Guide](/docs/user/getting-started) for what those mean in chat). A checkbox toggles whether web-search cost is included in the displayed cost columns. Models the current sovereignty profile excludes are shown dimmed with a "Not Selectable" badge, rather than hidden. This helps you see what changing the profile would unlock.

![The Guide tab's read-only model reference table, with jurisdiction, context window, and per-depth credit costs.](/docs-images/admin/llm-models/02-guide-tab.jpg)

## Next step

With a sovereignty profile chosen, go create or edit an **[Agent](/docs/admin/agents)** and pick its specific model from the now-filtered list.
