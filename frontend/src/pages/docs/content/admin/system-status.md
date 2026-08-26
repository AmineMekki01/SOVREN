# System Status

A live view of whether your tenant's integrations are actually working, not just configured. Use this when something seems broken and you need to know whether it is a sync problem, a connector problem, or something else.

## Overall banner

A single green or amber banner at the top: all operational, or something is degraded. It shows how long ago the page last refreshed.

## Knowledge Sources

A table of every [knowledge source](/docs/admin/knowledge-sources) with its sync status (Ready, Syncing, Pending, or Error), chunk count, which connector it uses, and how long ago it last synced. A source stuck on Error or Pending for a long time is the first place to look when an agent seems to be missing content it should have.

## Connectors

A grid of every configured [connector](/docs/admin/connectors) with its type and slug, confirming it is registered and reachable.

## Auto-refresh

The **Live** button toggles automatic refresh every 5 minutes. Click **Refresh** to check immediately instead of waiting.

## Next step

If a knowledge source shows Error here, open **[Knowledge Sources](/docs/admin/knowledge-sources)** for a manual resync.
