# LLM Models

This page controls tenant-wide model policy: which models are allowed at all, and how conversations are traced. It is not where you pick a specific agent's model. That happens individually when you create or edit an [agent](/docs/admin/manage-agents).

## Settings tab

- **Sovereignty Profile**: choose between `eu_sovereign` (strictest data-residency guarantee) and `frontier_eu_resident` (broader model access, still EU-resident). Each option shows exactly which models it makes available. Choosing `frontier_eu_resident` reveals an extra checkbox to also include the sovereign model set on top.
- **Embedding model**: shown read-only for reference (which model and dimensionality is used for retrieval embeddings). It is not configurable from here.

![The Settings tab: Sovereignty Profile options (EU Sovereign vs. Frontier EU-resident) and the read-only embedding model info box.](/docs-images/admin/llm-models/01-settings-tab.jpg)

- **Trace Capture**: controls how much of a conversation gets recorded in the observability and tracing stack. Options are `full`, `masked` (redacts sensitive content), or `off`. `full` is the default.

Click **Save Settings** to apply changes.

## Your model endpoints

Tenant admins can connect a model endpoint operated by their organization. It must expose the OpenAI-compatible API, be reachable by Sovren over public HTTPS on port 443, and resolve only to public IP addresses. Enter the endpoint's `/v1` URL and its API key; the key is encrypted when stored. The endpoint receives prompts sent to agents using its models.

After saving, click **Test** to check the connection and list the model IDs reported by the endpoint. Select a model, give it a display name and context window, then click **Add model**. It will appear in the model picker when you create or edit an agent. Use **Test** again to refresh the endpoint's model list, or delete the connection to remove its models from agent settings.

Private-network and laptop-only endpoints cannot be reached by the hosted Sovren service. They need a customer-managed public gateway or HTTPS proxy.

Customer-managed models are an explicit tenant choice outside Sovren's hosted-model sovereignty catalogue. The customer is responsible for the endpoint's hosting region, data processing terms, and regulatory compliance.

## Guide tab

A read-only reference table of every model available to the tenant: jurisdiction, context window, max output, and credit cost at each reasoning depth (Quick, Mid, Deep; see the [User Guide](/docs/user/getting-started) for what those mean in chat). A checkbox toggles whether web-search cost is included in the displayed cost columns. Models the current sovereignty profile excludes are shown dimmed with a "Not Selectable" badge, rather than hidden. This helps you see what changing the profile would unlock.

![The Guide tab's read-only model reference table, with jurisdiction, context window, and per-depth credit costs.](/docs-images/admin/llm-models/02-guide-tab.jpg)

## Next step

With a sovereignty profile chosen, go create or edit an **[Agent](/docs/admin/manage-agents)** and pick its specific model from the now-filtered list.
