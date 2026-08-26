# Analytics

While **[Usage](/docs/admin/usage)** tracks cost, Analytics tracks quality and adoption: is an agent actually being used, is it any good, and is it reliable. Pick a time window (7, 14, 30, or 90 days) at the top; every chart and table below uses it.

## Summary stats

Four totals across the whole tenant for the selected window: total messages, number of agents, total credits, and total users.

## Agent leaderboard

One row per agent, ranked by **Adoption Score**, highest first:

| Column | Meaning |
|---|---|
| Adoption Score | 0 to 100. See the formula below. Shown as a colored tag: green (70+), amber (40 to 69), red (below 40). |
| Up Rate | Percentage of thumbs-up among all thumbs feedback left on this agent's answers. |
| Error Rate | Percentage of turns that ended in an error. |
| Retention | Percentage of users who tried this agent and came back to use it again a week later. |
| Credits | Total credits this agent consumed in the window. |
| Top Model | The model this agent used the most. |

### The Adoption Score formula

Adoption Score is 60% **reach** (the percentage of your tenant's active users who tried this agent) plus 40% **1-week retention** (of those who tried it, the percentage who came back a week later). For a brand-new agent with no cohort old enough to measure retention yet, the score falls back to reach alone rather than counting the missing half as zero. Hover the score to see the exact numbers behind it.

## Charts

Four time series, each broken out per agent so you can compare agents on the same chart:

- **Adoption**: active users per day.
- **Feedback**: thumbs-up rate per day.
- **Errors**: error rate per day.
- **Retention**: percentage of each weekly cohort still active, by weeks since first use.

## Next step

For the underlying cost figures instead of quality, see **[Usage](/docs/admin/usage)**.
