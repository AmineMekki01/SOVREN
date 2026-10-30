# Usage

Every agent response costs **credits**, a normalized unit that accounts for model and token cost differences so you can compare usage across models on one scale. This page tracks how many credits your tenant has used, on what, and by whom.

## Credit status

The banner at the top always shows **credits used / credits included** for the current period, with a progress bar. The bar and the panel's color change with urgency: normal color under your alert threshold, warning color once you cross it, and danger color once you hit 100%. It also shows whether **overage** is enabled, meaning whether the tenant can keep using the app past its included credits (usually billed for the extra) or gets blocked until the next period.

## Daily usage chart

A bar chart of credits consumed per day, over a period you pick: 7, 14, 30, or 90 days. Hover a bar to see the exact date and credit count.

## Breakdown

Below the chart, tabs split total usage by **Agent**, **User**, or **Model**, each as a sortable table of names and credit totals. This is the fastest way to answer "what is actually driving our usage."

## Plan settings

Admins and AI admins see a fourth tab, **Plan Settings**, to configure:

- **Monthly credits**: how many credits the tenant gets per period.
- **Alert threshold**: the percentage of the monthly credits that triggers the warning color on the status banner.
- **Overage**: a toggle for whether usage is allowed to continue past the monthly credits.

## Recent requests

A paginated table of individual requests: timestamp, user, agent, model, call count, and credits. Filter it by agent, user, or model using the dropdowns above the table, useful for tracing an unexpected spike back to a specific request.

## Prompt cache

When a model provider supports prompt caching, the platform reuses the stable
part of a request (agent instructions, tool schemas and earlier conversation
content) and reports the reused input tokens as **cache reads**. The staff
version of this page shows the period's cache summary: cache reads and writes,
input cache share, and how many calls reported cache data.

Unknown is not a miss. Older calls and providers that do not report cache
details are shown as unknown, not as zero reuse. Cache share is a share of
input tokens, not the percentage saved on the whole bill: output, cache writes,
uncached input, retries and markup are still billed.

For a coding conversation, open **Session cost and prompt cache** in the
workspace panel to see that conversation's per-model totals and recent calls.

## Next step

For per-agent quality metrics rather than cost, see **[Analytics](/docs/admin/analytics)**.
