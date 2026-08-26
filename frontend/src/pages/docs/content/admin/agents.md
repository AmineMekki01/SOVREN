# Agents

An agent is the thing end-users actually chat with. It is a named configuration: model, system prompt, knowledge, tools, workflow, and routing behavior, that you edit as a **draft** and then **publish** when it is ready. Publishing keeps a version history you can roll back to.

![The Agents list, showing model, knowledge, tools, and publish status per agent.](/docs-images/admin/agents/01-list.jpg)

## Create an agent

Build one from scratch here, or start from a ready-made configuration in **[Agent Templates](/docs/admin/agent-templates)** and adjust it afterward.

1. Go to **Agents** and click **Create Agent**.
2. Fill in Slug (locked once created), Name, Description, Owner (defaults to you), an **LLM Model** (grouped by provider, filtered by the tenant's [sovereignty profile](/docs/admin/llm-models)), and a **System Prompt**.

   ![The Create Agent panel: Slug, Name, Description, Owner, LLM Model, and System Prompt.](/docs-images/admin/agents/02-create-form.jpg)

3. Click **Create Agent**. This opens the agent's configuration panel.

## Configuring an agent

The configuration panel's sidebar is organized into four groups:

**Define**
- **Overview**: name, description, owner, model, agent type (Standard, Deep Research, Data Analysis, or Legal; each type has its own extra config, for example iteration limits for Deep Research or a guidelines file upload for Legal), and a memory toggle.

  ![The Overview tab for an agent: name, model, description, owner, agent type, and memory toggle.](/docs-images/admin/agents/03-overview-tab.jpg)

- **Knowledge**: toggle which [knowledge sources](/docs/admin/knowledge-sources) this agent can retrieve from, whether it accepts file uploads from users mid-conversation, and how many chunks it retrieves per query (top-K).

  ![The Knowledge tab, showing connected knowledge sources, retrieval top-K, and the upload-permission toggle.](/docs-images/admin/agents/04-knowledge-tab.jpg)

- **Skills**: attach agent-specific skills, plus browse a shared skill library ("Manage Library") that any agent can pull from. Maintain that shared library from **[Skills](/docs/admin/skills)**.

  ![The Skills tab, showing an agent-specific skill and the shared skill library.](/docs-images/admin/agents/05-skills-tab.jpg)

**What it can do**
- **Tools**: a searchable picker over the [tool catalog](/docs/admin/tools) to add or remove what this agent can call.

  ![The Tools tab, showing an attached Snowflake query tool.](/docs-images/admin/agents/06-tools-tab.jpg)

- **Agent to Agent**: choose whether this agent **Answers on its own** (handles the whole conversation with its own knowledge, tools, and skills; the right choice for most specialists), **Enable Routing** (classifies user intent and routes the conversation to a single specialist agent), or **Enable Orchestration** (acts as a supervisor, calling multiple child agents and combining their outputs). This is what lets end-users `@mention` a different agent mid-conversation. See the [User Guide](/docs/user/mentioning-agents).

  ![The Agent to Agent tab: "Answers on its own" / "Enable Routing" / "Enable Orchestration" options.](/docs-images/admin/agents/07-routing-tab.jpg)

- **Workflow**: attach a pre-built [workflow](/docs/admin/workflows) for this agent to follow.

  ![The Workflow tab (an agent with none attached yet: the empty state and "Attach workflow" button).](/docs-images/admin/agents/08-workflow-tab.jpg)

**How people meet it**
- **Suggested Prompts**: up to 6 example starter prompts shown to end-users for this agent.

  ![The Suggested Prompts tab, where you configure up to 6 starter prompts.](/docs-images/admin/agents/09-prompts-tab.jpg)

- **Deploy**: visibility setting. Choose **All** users, **Admin Only**, or **Restricted** to a specific allow-list, with an optional beta-user subset. A "Send Announcement" button notifies users when you make it available.

  ![The Deploy tab: visibility, allowed users, and the "Send announcement" button.](/docs-images/admin/agents/10-deploy-tab.jpg)

- **Versions**: see below.

**How it's doing**
- **Evaluation**: eval test sets, runs, and schedules for regression-testing the agent's answers. See below.
- **Feedback**: user-submitted feedback on this agent's responses. See below.

## Evaluation

Evaluation checks whether the agent still answers correctly after you change something, a system prompt edit, a new knowledge source, a model swap, by running it against a fixed set of question and expected-answer pairs and scoring the results. The tab has three sub-tabs.

### Test Sets

A test set is a named group of tests. Click **New Test Set**, give it a name and an optional description, then expand it and click **Add Test** to add individual tests. Each test is a **question** (what you would ask the agent) and an **expected answer** (what a correct response looks like). Group tests by topic or by the change they guard against, for example one set for pricing questions and another for policy questions.

![A test set expanded, showing three question/expected-answer pairs.](/docs-images/admin/agents/12-evaluation-tests-tab.jpg)

### Runs

A run executes every test in the test sets you pick against the agent's current config, and scores each answer on three metrics:

| Metric | What it measures |
|---|---|
| Answer correctness | How closely the actual answer matches the expected answer. |
| Faithfulness | Whether the answer is actually supported by the knowledge the agent retrieved, not made up. |
| Answer relevancy | Whether the answer actually addresses the question asked. |

1. Click **Launch Run**, name it, and set a **threshold** (0 to 1) per metric with the sliders. A test only passes if every metric clears its threshold.
2. Pick which test sets to run.
3. Click **Launch**. The run appears in the Runs table with its status (Pending, Running, Completed, or Failed), a **Draft** or **Published** tag showing whether it tested your unsaved changes or the live agent, and a pass rate.

   ![The Runs table, showing a completed run with a 0/3 pass rate.](/docs-images/admin/agents/13-evaluation-runs-tab.jpg)

4. Click a completed run to see per-test results: the actual answer the agent gave, its score, a pass or fail badge per metric, and (for retrieval-backed answers) the retrieved context chunks. Click a context to read it in full, or click **Trace** to open the complete execution trace for that test.

   ![A run's detail view, showing per-test pass/fail, per-metric scores, the actual answer, and retrieved context.](/docs-images/admin/agents/14-evaluation-run-detail.jpg)

### Schedules

A schedule reruns chosen test sets automatically on a recurring cadence (every N minutes, hours, days, weeks, months, or years), with its own thresholds, a start date, and an optional end date. Use this to catch regressions from things that are not agent edits: a knowledge source resync, a model version change upstream, and so on. Toggle a schedule off with the power icon without deleting it.

![The Schedules tab, showing a weekly schedule.](/docs-images/admin/agents/15-evaluation-schedules-tab.jpg)

### Evaluation and publishing

If the agent has a completed eval run for its current config and that run failed its thresholds, **Publish** is blocked and shows which metrics failed. You can override this with **Publish Anyway**, which publishes despite the failing run and records that the publish happened despite a failing evaluation.

### Worked example

Testing a finance agent's handling of a reimbursement policy question, end to end:

1. In **Test Sets**, create a set named `Reimbursement policy`.
2. Add a test: question `"What is the per-diem for international travel?"`, expected answer `"$75 per day for international travel, per the T&E policy."`.
3. Add two or three more tests covering related questions (domestic per-diem, receipt requirements).
4. In **Runs**, click **Launch Run**, name it `Pre-publish check`, leave the default thresholds, select the `Reimbursement policy` test set, and launch.
5. Once it completes, open it. A high faithfulness score with a low answer-correctness score means the agent is answering from the real connected policy document, just not what you assumed it says. Open the retrieved context to see the actual wording, then fix the expected answer in the test, not the agent. A low faithfulness score with the agent's answer sounding generic instead means the opposite problem, check that the right document is connected on the **Knowledge** tab.
6. Fix whichever side was wrong, rerun, and once it passes, publish. If you skip straight to Publish while the last run is still failing, you will see the gate and can choose **Publish Anyway** if you are confident the failure does not matter for this release.
7. In **Schedules**, add a weekly schedule against the same test set, so a later change to the policy document or the agent's prompt gets caught automatically instead of waiting for the next manual run.

## Feedback

End-users can rate any assistant response with a thumbs-up or thumbs-down and an optional comment, directly in chat. This tab is where those ratings land for this agent.

The summary row shows total feedback, thumbs-up count, thumbs-down count, and the positive rate. Below it, a table lists every rating with its date, the user, and whether a comment or screenshot was attached.

![The Feedback tab, showing the summary stats and one thumbs-down rating with a comment.](/docs-images/admin/agents/16-feedback-tab.jpg)

Click a row to open the full detail: the user's comment, the actual conversation messages around that response, any tool calls the agent made (with arguments and results), retrieved knowledge sources, and any actions the response led to (like a Jira ticket it filed). A thumbs-down with a comment is usually the fastest way to find out what is actually wrong with an agent, faster than reading the Analytics leaderboard's error rate.

![A feedback detail view: the user's comment, the conversation snapshot, and the tool call the agent made to answer.](/docs-images/admin/agents/17-feedback-detail.jpg)

## Draft, publish, and versions

Changes save as a draft. A dot and "unsaved changes" indicator appear in the header. **Save** persists the draft without making it live. **Test Draft** opens chat with the unpublished draft so you can try it before anyone else sees it. **Publish** opens a notes field and makes the draft live. If it fails an evaluation gate, you are offered a "Publish Anyway" override. **Discard Draft** throws away unsaved changes and reverts to the last published version.

The **Versions** tab lists every past published version with its author, date, and notes. Click **View** to compare a version against the current one, or **Restore** to roll back to it. Restoring creates a new version rather than rewriting history.

![The Versions tab, showing full publish history with View/Restore actions.](/docs-images/admin/agents/11-versions-tab.jpg)

## Deleting

The trash icon opens a confirmation that warns you if other agents route to this one through their Agent to Agent tab. Repoint those first if you do not want to break their routing.

## Next step

Once published with the right visibility, the agent is ready for end-users. Point them at the **[User Guide](/docs/user/getting-started)**.
