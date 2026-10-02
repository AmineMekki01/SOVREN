# Workflows

A workflow is a fixed, multi-step procedure built with a visual diagram editor. Use it when an agent should follow a defined sequence of steps instead of reasoning freely about which tool to use next. Workflows are built standalone on this page, then attached to one or more agents.

![The Workflows list, showing each workflow's name and how many agents it's assigned to.](/docs-images/admin/workflows/01-list.jpg)

## Create a workflow

1. Go to **Workflows** and click **New Workflow**.
2. Enter a slug (lowercase letters, numbers, `-` or `_`, must start with a letter). This opens the workflow editor.

   ![The "New Workflow" modal, which only asks for a slug before opening the editor.](/docs-images/admin/workflows/02-new-workflow-modal.jpg)

3. A new workflow starts with one input node (query and context) already wired to an output node (result). Build the rest of the sequence between them on the canvas.

## Node types

A workflow is a diagram of connected nodes. Data flows along the arrows from one node to the next. Click **+ Add node** to add any of the six node types below. Two more (input and output) are created for you automatically and cannot be added manually.

| Node type | What it does | Configuration |
|---|---|---|
| **Input** *(automatic)* | Declares the named fields the workflow accepts when it starts, for example `query`. Every other node can read these as `input.<name>`. | The list of field names and descriptions. |
| **Output** *(automatic)* | Picks one value produced somewhere in the workflow as the final result. | A dropdown of every variable produced upstream. |
| **Agent** | Hands the task to one of your existing configured agents, with its full persona, tools, and knowledge, plus instructions you write for this step. This is the most capable node type, because it reasons like a full agent, not just a single call. | Which agent to call, and a text field for instructions describing what it should do at this step. |
| **Tool** | Calls one registered tool directly (from the [Tool Catalog](/docs/admin/tools)), skipping any agent reasoning. Faster and more predictable than an Agent node when you already know exactly which tool to run. | Which tool to call, its input values, and the name to store its output under. |
| **HTTP** | Calls an external API. Use this for systems that do not have a built-in connector type. | Method (GET, POST, PUT, PATCH, DELETE), URL, headers, query parameters, request body, authentication (API key, bearer token, or basic auth, referencing a stored [Secret](/docs/admin/secrets)), and which fields to pull out of the response. |
| **Transform** | Reshapes data with no external call and no LLM involved. Pure, fast, and free. Use it to pick fields out of an earlier node's output or combine several values into one. | One or more named outputs, each defined by a JMESPath expression (a small query language for JSON) over upstream variables. |
| **Summarize** | A single lightweight LLM call. It renders a text template you write against upstream variables and returns the model's response. Cheaper and simpler than an Agent node, but it has no tools and no persona: use it purely to condense or rephrase text. | An instructions template. |
| **Ask User** | Pauses the whole workflow run and asks the end-user a question before continuing. The run's status becomes "paused" until they answer, then execution resumes from that point with their answer available as this node's output. | The question, and either "text" (free-form answer) or "options" (a multiple-choice list you define). |

A workflow can have at most 15 nodes, not counting the automatic input and output nodes.

## Branching with conditions

Branching lives on the arrows between nodes, not on the nodes themselves. Click an arrow to add a condition to it: pick which upstream value to check, an operator (`equals`, `not equals`, `contains`, `does not contain`, `is empty`, `is not empty`), and a value to compare against. An arrow with no condition always fires. A conditional arrow only passes data forward when its condition matches, which is how you build an if/else-style branch: give two arrows leaving the same node opposite conditions, and only one path runs.

## Send an email, with human approval

The **Send email** tool (category *Communication* in the Tool Catalog) sends one email through the platform mailer. To use it in a workflow:

1. Assign **Send email** to the agent on its Tools tab.
2. Add a **Tool** node and pick **Send email**. Its arguments appear as labeled rows (`to`, `subject`, `body`, optional `to_name`). Each field takes either a variable picked from the suggestions (`input.recipient`, `draft.output`, ...), a fixed value you type (`ops@acme.com`), or text mixing both (`Report: {{draft.subject}}`).
3. To require a human confirmation before anything is sent, put an **Ask User** node in front of it with options like *Send / Cancel*, then add a condition on the arrow into the email node: `output` **equals** `Send`. The run pauses on the question (which can embed variables, e.g. `Send {{draft.subject}} to {{input.recipient}}?`) and only continues if the user approves.

The node returns a JSON object like `{"sent": true}` or `{"sent": false, "error": "..."}`, so a downstream conditional arrow can react to a failed send. Error codes: `email_not_configured` (no mailer set up), `invalid_recipient`, `empty_subject_or_body`, `content_too_large`, `provider_rejected`, and for connector-bound tools `connector_not_found`, `connector_credentials_invalid`, and `smtp_auth_failed` (missing or rejected SMTP login, for example a Gmail account without an app password).

### Sending from your own address

By default emails go out under the platform sender (`EMAIL_FROM`). To send from your own account instead:

1. In [Secrets](/docs/admin/secrets), create an **SMTP Email** secret with your mail server's host, port (465 for SSL, otherwise STARTTLS is used), username/password, and the sender address. For Gmail, the username is the full address and the password must be an app password; see [Secrets](/docs/admin/secrets) for details.
2. In [Connectors](/docs/admin/connectors), create an **SMTP Email** connector pointing at that secret.
3. In the [Tool Catalog](/docs/admin/tools), edit the **Send email** tool (or create a second one) and select the SMTP connector. Leave it empty to keep the platform mailer.

A connector-bound tool always sends through that account; the caller can never pick a different sender at run time.

## Reading and writing files in S3

The three S3 tools (`s3_list_objects`, `s3_get_object`, `s3_put_object` in the [Tool Catalog](/docs/admin/tools)) let a workflow browse, read, and write objects inside one connector's bucket and allowed prefixes. A typical recipe: an Agent node drafts a report, then a Tool node runs `s3_put_object` with `key` typed literally (`exports/weekly.md`) or built from inputs (`exports/{{input.week}}.md`) and `content` mapped to the report output.

Each returns a JSON object with `ok` plus the result (`objects`, `content`/`etag`) or an `error`: `connector_not_found`, `connector_credentials_invalid`, `bucket_not_configured` (neither connector nor tool names a bucket), `bucket_scope_conflict` (tool bucket differs from the connector's), `key_not_allowed` (outside the connector's allowed prefixes), `not_found`, `empty_content`, `too_large`, `invalid_key`, `access_denied`, `s3_error`. A conditional arrow can branch on `ok` or a specific error code.

## Other toolbar controls

- **Branch**: a shortcut that adds a second Agent node reading the currently selected node's output, positioned below it. Useful for quickly starting a second path from one node. It does not add a condition by itself; add one on the arrow afterward if you want it to be conditional.
- **Reflow**: purely cosmetic. It resets every node back to an automatic grid layout. It has no effect on logic.
- **YAML**: the same node and arrow structure as raw YAML, which you can edit directly. Changes here and on the canvas stay in sync with each other.
- **Test**: run the workflow with sample input to see what each node produces, without publishing it.

## Example: Employee Offboarding

Here is a real workflow from this environment, showing five of the six addable node types plus a conditional arrow:

![The visual workflow editor: a diagram of connected nodes with inputs and outputs, plus Edit/YAML/Test controls and a Publish button.](/docs-images/admin/workflows/03-editor-canvas.jpg)

1. **Fetch Employee Record** (HTTP node): looks up the departing employee's department from an internal API, using the employee ID from the input.
2. **HR Exit Checklist** (Agent node): an HR-specialist agent reads the department and produces the correct offboarding checklist for that department.
3. **Schedule Equipment Pickup** (HTTP node): if equipment return is required, calls an internal API to schedule a pickup and returns a `pickup_id`. This arrow only fires when the checklist's answer equals "Yes," which is the conditional branch in action.
4. **Ask: Equipment Return** and **Ask: Manager Note** (two Ask User nodes): pause the run to collect a confirmation from IT and a closing note from the employee's manager.
5. **Combine Notes** (Transform node): joins the checklist, the manager's note, and the equipment status into one structured value, with no LLM call needed for this step.
6. **Final Summary** (Summarize node): turns the combined notes into a short, readable summary, which becomes the workflow's output.

This shape, "gather data, call an agent to reason about it, branch on the result, ask a human when needed, then summarize," is a common pattern worth reusing for other approval or checklist-style processes.

## Tool nodes and MCP tools

A Tool node can run any catalog tool, including tools imported from an **[MCP connector](/docs/admin/connectors)**. For an imported MCP tool, the node's named inputs map to the remote tool's declared schema properties; values are checked against that schema (and JSON-coerced only for declared number, boolean, object, or array properties) before the remote server is called. The result is a JSON envelope: `ok` with `content` text blocks and optional `structured_content`, or `ok: false` with a stable error code. Remote tool errors surface as `ok: false`, not as a workflow crash, so you can branch on them.

## Editing

The editor has two tabs: **Overview** (name, enabled or disabled toggle) and **Workflow** (the diagram canvas itself). Changes are saved as a **draft**. Use **Save Draft** to persist without publishing, or **Discard Draft** to throw away unpublished changes. The **Versions** panel lets you review and roll back to a previous published version, the same way agent versioning works.

## Attaching to an agent

A workflow is not used by anything until it is attached. Open the agent that should use it, go to its **Workflow** tab, search the workflow catalog, and click **Attach**. From that same tab you can click **Open** later to jump straight back into the editor.

## Deleting

The trash icon on the workflow list warns you if any agents are still attached, shown as an assigned-agents count, and requires a **Force Delete** confirmation if so. Detach it from those agents first if you do not want to force it.

## Next step

Attach the workflow to an **[Agent](/docs/admin/manage-agents)** from that agent's Workflow tab.
