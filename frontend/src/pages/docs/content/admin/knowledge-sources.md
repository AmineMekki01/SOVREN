# Knowledge Sources

A knowledge source is a specific piece of content: a Notion database or page, an S3 bucket, or a Google Drive folder. It gets synced and made searchable so an agent can retrieve from it. Knowledge sources are attached to individual agents from the agent's **Knowledge** tab. This page is where you create and maintain them.

![The Knowledge Sources list, showing each source's type badge, status, chunk count, connector, and S3 path.](/docs-images/admin/knowledge-sources/01-list.jpg)

## Create a source

1. Go to **Knowledge Sources** and click **Add Source**.
2. Fill in Slug and Name, then pick the **Source Type**: Notion, S3 Bucket, or Google Drive.
3. Pick a **Connector** of the matching type. Create one first under [Connectors](/docs/admin/connectors) if none exists.

   ![The "New Knowledge Source" modal with Source Type set to S3 Bucket and a connector selected.](/docs-images/admin/knowledge-sources/02-add-modal.jpg)

4. Point at the actual content:
   - **Notion**: switch between browsing Databases or Pages, click Browse, and pick one from the results, or paste a Database or Page ID directly.
   - **S3**: click "List Buckets" and pick one, or enter a bucket name manually, plus an optional folder prefix to scope the sync to a subfolder.
   - **Google Drive**: click "Browse Drive" and navigate folders using the breadcrumb trail at the top, then click "Use this folder," or pick a specific folder from the list, or paste a folder ID manually.

   The browse pattern is the same shape for all three types. Pictured below is the S3 flow after clicking "List Buckets":

   ![After clicking "List Buckets," the bucket dropdown and manual-entry fields that appear.](/docs-images/admin/knowledge-sources/03-bucket-list.jpg)

5. Click **Create Source**.

## Syncing

A new source starts in **pending** status. Click **Sync** on its row to pull content in. The button spins while syncing, and the status badge updates to **syncing**, then **ready** (or **error** or **partial** if some documents failed). Click **Details** on any source to see per-document chunk counts and last-modified dates, and to re-check the status without re-ingesting.

![The sync-status modal for an existing source, showing doc count, chunk count, and the per-document table.](/docs-images/admin/knowledge-sources/04-sync-details.jpg)

Running Sync again at any time picks up new or changed content since the last sync.

## Searching and filtering

Use the search box above the list to filter by name, slug, or connector name, and the type or status dropdowns to narrow the list. This helps once you have more than a handful of sources.

![The search box filtering the list down to a single matching source.](/docs-images/admin/knowledge-sources/05-search-filter.jpg)

## Renaming and deleting

The pencil icon renames a source in place. The trash icon opens a confirmation before deleting. Deleting a source removes its ingested documents and chunks from retrieval, so any agent using it loses access to that content immediately.

## Next step

Attach the source to an agent from that agent's **Knowledge** tab. See **[Agents](/docs/admin/manage-agents)**.
