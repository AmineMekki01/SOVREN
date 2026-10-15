import { beforeAll, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("@/lib/api", () => ({
  api: {
    listSecrets: vi.fn().mockResolvedValue([]),
    listToolDefinitions: vi.fn().mockResolvedValue([]),
    getWorkflowHttpPolicy: vi.fn().mockResolvedValue({ max_timeout_seconds: 120 }),
    createIssueReport: vi.fn(),
  },
}));

vi.mock("./YamlEditorPanel", () => ({
  default: ({ value, onChange, error }: { value: string; onChange: (next: string) => void; error?: string | null }) => (
    <div>
      {error && <div>{error}</div>}
      <textarea aria-label="yaml editor" value={value} onChange={(e) => onChange(e.target.value)} />
    </div>
  ),
}));

import WorkflowDiagramEditor from "./WorkflowDiagramEditor";
import { api } from "@/lib/api";
import type { AgentSetting, AgentWorkflowUpsert, WorkflowEdge, WorkflowInputDeclaration, WorkflowNode } from "@/lib/api";

// @xyflow/react measures its pane via ResizeObserver, which jsdom doesn't
// implement. A no-op stub is enough for nodes/edges to render normally.
//
// Note: React Flow only renders an edge's own SVG path once its connected
// nodes are "measured" with real (non-zero) dimensions -- which never
// happens with a no-op stub, since nothing ever invokes the callback. So
// tests that need to select or inspect an edge go through the "Outgoing
// connections" list in the node panel instead of clicking the canvas edge
// directly; that list is plain DOM, unaffected by React Flow's layout
// measurement, and doubles as a more discoverable real-world affordance
// than a thin, easy-to-miss line on the canvas.
beforeAll(() => {
  // @ts-expect-error test polyfill
  global.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-2",
    slug: "support",
    name: "Support",
    description: "",
    llm_model: null,
    system_prompt: "",
    retrieval_top_k: 5,
    retrieval_enabled: true,
    web_search_enabled: false,
    web_search_max_results: 5,
    jira_tickets_limit: 20,
    connected_sources: [],
    tools: [],
    is_orchestrator: false,
    is_router: false,
    routes_to: [],
    suggested_prompts: [],
    visibility: "all",
    created_by: null,
    allow_uploads: true,
    allowed_users: [],
    beta_users: [],
    agent_type: "standard",
    research_config: null,
    legal_config: null,
    memory_enabled: false,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    draft_config: null,
    is_published: false,
    published_at: null,
    published_version_id: null,
    ...overrides,
  };
}

function makeNode(overrides: Partial<WorkflowNode> = {}): WorkflowNode {
  return {
    id: "step_1",
    agent_slug: "support",
    label: "Step 1",
    instructions: "Do the thing",
    inputs: [{ name: "query", source: "input.query", description: "" }],
    outputs: [{ name: "result", description: "" }],
    prompt_template: null,
    output_var: "result",
    position: { x: 100, y: 100 },
    ...overrides,
  };
}

function makeWorkflow(
  nodes: WorkflowNode[],
  edges: WorkflowEdge[] = [],
  inputFields: WorkflowInputDeclaration[] = [{ name: "query", description: "" }],
): AgentWorkflowUpsert {
  const inputNode: WorkflowNode = {
    id: "input",
    type: "input",
    input_config: { fields: inputFields },
  };
  return {
    name: "Test Workflow",
    description: "",
    enabled: false,
    definition: { nodes: [...nodes, inputNode], edges },
  };
}

const agents = [makeAgent()];

describe("WorkflowDiagramEditor", () => {
  it("shows a prompt to select a workflow when workflow is null", () => {
    render(
      <WorkflowDiagramEditor workflowKey="hr" agentSlug="hr" agents={agents} workflow={null} onChange={vi.fn()} onTestRun={vi.fn()} />
    );

    expect(screen.getByText("workflowEditor.selectWorkflowPrompt")).toBeInTheDocument();
  });

  it("renders the seeded node and auto-selects the first node in the side panel", () => {
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );

    expect(screen.getByText("Step 1")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Step 1")).toBeInTheDocument();
  });

  it("shows the click-node hint when the pane is clicked and nothing is selected", () => {
    const { container } = render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.click(container.querySelector(".react-flow__pane")!);

    expect(screen.getByText("workflowEditor.clickNodeHint")).toBeInTheDocument();
    expect(screen.queryByDisplayValue("Step 1")).not.toBeInTheDocument();
  });

  it("clicking a node selects it and shows its data in the side panel", () => {
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([
          makeNode({ id: "step_1", label: "Step 1", position: { x: 100, y: 100 } }),
          makeNode({
            id: "step_2",
            label: "Step 2",
            instructions: "Do the next thing",
            inputs: [{ name: "context", source: "step_1.result", description: "" }],
            outputs: [{ name: "result_2", description: "" }],
            output_var: "result_2",
            position: { x: 400, y: 100 },
          }),
        ])}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("Step 2"));

    expect(screen.getByDisplayValue("Step 2")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Do the next thing")).toBeInTheDocument();
  });

  it("editing the node label field updates the node and calls onChange", () => {
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.change(screen.getByDisplayValue("Step 1"), { target: { value: "Greet the user" } });

    expect(screen.getByText("Greet the user")).toBeInTheDocument();
    const last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].label).toBe("Greet the user");
  });

  it("selecting a different agent for the node updates its data and calls onChange", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={[makeAgent({ slug: "support", name: "Support" }), makeAgent({ slug: "billing", name: "Billing" })]}
        workflow={makeWorkflow([makeNode({ agent_slug: "support" })])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    await user.selectOptions(screen.getByDisplayValue("Support"), "billing");

    const last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].agent_slug).toBe("billing");
  });

  it("editing the instructions textarea updates the node and calls onChange", () => {
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.change(screen.getByDisplayValue("Do the thing"), { target: { value: "Answer politely" } });

    const last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].instructions).toBe("Answer politely");
  });

  it("adding and removing an input field updates the node's inputs", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode({ inputs: [] })])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    await user.click(screen.getAllByText("workflowEditor.add")[0]);

    let last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].inputs).toHaveLength(1);

    await user.click(screen.getByTitle("workflowEditor.removeInputTooltip"));

    last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].inputs).toHaveLength(0);
  });

  it("adding and removing an output field updates the node's outputs", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode({ outputs: [] })])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    await user.click(screen.getAllByText("workflowEditor.add")[1]);

    let last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].outputs).toHaveLength(1);

    await user.click(screen.getByTitle("workflowEditor.removeOutputTooltip"));

    last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].outputs).toHaveLength(0);
  });

  it("switching an agent node to JSON response format reveals per-output JSON path fields and serializes them", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode({ outputs: [{ name: "summary", description: "" }, { name: "risk_level", description: "" }] })])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    expect(screen.queryByPlaceholderText("workflowEditor.outputJsonPathPlaceholder")).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("workflowEditor.responseFormatLabel"), "json");

    let last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].response_format).toBe("json");

    const pathInputs = screen.getAllByPlaceholderText("workflowEditor.outputJsonPathPlaceholder");
    expect(pathInputs).toHaveLength(2);
    fireEvent.change(pathInputs[1], { target: { value: "risk.level" } });

    last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0].outputs[1]).toMatchObject({ name: "risk_level", path: "risk.level" });
  });

  it("clicking 'Add Node' opens a type menu, and choosing Agent appends a new connected agent node", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    await user.click(screen.getByText("workflowEditor.addNode"));
    await user.click(screen.getByText("workflowEditor.nodeTypeAgent"));

    const last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes).toHaveLength(4);
    const newNode = last.definition.nodes[last.definition.nodes.length - 1];
    expect(newNode.agent_slug).toBe("support");
    expect(last.definition.edges.find((e: WorkflowEdge) => e.target === newNode.id)).toMatchObject({ source: "step_1", target: newNode.id });
  });

  it("Add Node menu creates an http node with default config", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    await user.click(screen.getByText("workflowEditor.addNode"));
    await user.click(screen.getByText("workflowEditor.nodeTypeHttp"));

    const last = onChange.mock.calls.at(-1)?.[0];
    const newNode = last.definition.nodes[last.definition.nodes.length - 1];
    expect(newNode.type).toBe("http");
    expect(newNode.http_config.method).toBe("GET");
  });

  it("Add Node menu creates a tool node and allows selecting a catalog tool", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    vi.mocked(api.listToolDefinitions).mockResolvedValue([{
      id: "tool-1", slug: "query-revenue", name: "Query Revenue", description: "Use for revenue questions.", handler_key: "snowflake_query", connector_slug: "snowflake-prod", resource_scope: { allowed_tables: ["REVENUE"] }, input_schema: null, category: "Snowflake", read_only: true, is_enabled: true, created_by: null, created_at: "", updated_at: "",
    }]);
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    await user.click(screen.getByText("workflowEditor.addNode"));
    await user.click(screen.getByText("workflowEditor.nodeTypeTool"));
    await user.selectOptions(screen.getByLabelText("workflowEditor.toolDefinitionLabel"), "query-revenue");

    const last = onChange.mock.calls.at(-1)?.[0];
    const newNode = last.definition.nodes[last.definition.nodes.length - 1];
    expect(newNode.type).toBe("tool");
    expect(newNode.tool_slug).toBe("query-revenue");
    expect(newNode.inputs[0].name).toBe("sql");
  });

  it("Add Node menu creates a transform node with one default output", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    await user.click(screen.getByText("workflowEditor.addNode"));
    await user.click(screen.getByText("workflowEditor.nodeTypeTransform"));

    const last = onChange.mock.calls.at(-1)?.[0];
    const newNode = last.definition.nodes[last.definition.nodes.length - 1];
    expect(newNode.type).toBe("transform");
    expect(newNode.transform_config.outputs).toHaveLength(1);
  });

  it("editing an http node's URL and method updates the serialized definition", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );
    await user.click(screen.getByText("workflowEditor.addNode"));
    await user.click(screen.getByText("workflowEditor.nodeTypeHttp"));

    const urlInput = screen.getByLabelText("workflowEditor.httpUrlLabel");
    await user.type(urlInput, "https://api.example.com/x");
    await user.selectOptions(screen.getByLabelText("workflowEditor.httpMethodLabel"), "POST");

    const last = onChange.mock.calls.at(-1)?.[0];
    const node = last.definition.nodes[last.definition.nodes.length - 1];
    expect(node.http_config.url).toBe("https://api.example.com/x");
    expect(node.http_config.method).toBe("POST");
  });

  it("sends a justification when an admin requests a higher HTTP timeout", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createIssueReport).mockResolvedValue({} as never);
    const httpNode: WorkflowNode = {
      id: "fetch", type: "http", label: "Fetch",
      http_config: { method: "GET", url: "https://api.example.com/orders", query_params: [], headers: [], body_type: "none", body: null, auth: { type: "none" }, timeout_seconds: 30, outputs: [] },
      output_var: "output",
    };
    render(<WorkflowDiagramEditor workflowKey="hr" agentSlug="hr" agents={agents} workflow={makeWorkflow([httpNode])} onChange={vi.fn()} onTestRun={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: "Need more time? Request a higher tenant limit" }));
    await user.type(screen.getByLabelText("Reason for timeout increase"), "Our reporting provider needs three minutes to generate the export.");
    await user.click(screen.getByRole("button", { name: "Send request" }));

    expect(api.createIssueReport).toHaveBeenCalledWith(expect.objectContaining({
      subject: "Workflow HTTP timeout increase request: 180 seconds",
      description: expect.stringContaining("reporting provider"),
    }));
    expect(await screen.findByText(/Your request was sent to Sovren/)).toBeInTheDocument();
  });

  it("selecting bearer auth on an http node shows a secret picker", async () => {
    (api.listSecrets as ReturnType<typeof vi.fn>).mockResolvedValue([
      { id: "s1", slug: "my-api", name: "My API", secret_type: "custom", connector_count: 0, created_at: "", updated_at: "" },
    ]);
    const user = userEvent.setup();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );
    await user.click(screen.getByText("workflowEditor.addNode"));
    await user.click(screen.getByText("workflowEditor.nodeTypeHttp"));

    await user.selectOptions(screen.getByLabelText("workflowEditor.httpAuthTypeLabel"), "bearer");

    expect(await screen.findByLabelText("workflowEditor.httpAuthSecretLabel")).toBeInTheDocument();
  });

  it("editing a transform node's output path updates the serialized definition", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );
    await user.click(screen.getByText("workflowEditor.addNode"));
    await user.click(screen.getByText("workflowEditor.nodeTypeTransform"));

    const pathInput = screen.getByPlaceholderText("workflowEditor.transformOutputPathPlaceholder");
    await user.type(pathInput, "step_1.output");

    const last = onChange.mock.calls.at(-1)?.[0];
    const node = last.definition.nodes[last.definition.nodes.length - 1];
    expect(node.transform_config.outputs[0].path).toBe("step_1.output");
  });

  it("adding a transform output appends a new named path field", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );
    await user.click(screen.getByText("workflowEditor.addNode"));
    await user.click(screen.getByText("workflowEditor.nodeTypeTransform"));
    await user.click(screen.getByText("workflowEditor.transformAddOutput"));

    const last = onChange.mock.calls.at(-1)?.[0];
    const node = last.definition.nodes[last.definition.nodes.length - 1];
    expect(node.transform_config.outputs).toHaveLength(2);
  });

  it("disables 'Add Node' once the workflow node cap is reached", () => {
    const nodes = Array.from({ length: 15 }, (_, i) =>
      makeNode({ id: `step_${i + 1}`, label: `Step ${i + 1}`, position: { x: i * 340, y: 0 } })
    );
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow(nodes)}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );

    expect(screen.getByText("workflowEditor.addNode").closest("button")).toBeDisabled();
  });

  it("disables 'Branch' with no node selected, and adds a branch connected to the active node", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const { container } = render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.click(container.querySelector(".react-flow__pane")!);
    expect(screen.getByText("workflowEditor.branch").closest("button")).toBeDisabled();

    fireEvent.click(screen.getByText("Step 1"));
    await user.click(screen.getByTitle("workflowEditor.addBranchTooltip"));

    const last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes).toHaveLength(4);
    const branchEdge = last.definition.edges.find((e: WorkflowEdge) => e.source === "step_1" && e.target !== "output");
    expect(branchEdge).toBeDefined();
    expect(last.definition.nodes.find((n: WorkflowNode) => n.id === branchEdge!.target)?.agent_slug).toBe("support");
  });

  it("deleting the selected node removes it and its edges, and moves selection elsewhere", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow(
          [
            makeNode({ id: "step_1", label: "Step 1", position: { x: 100, y: 100 } }),
            makeNode({ id: "step_2", label: "Step 2", position: { x: 400, y: 100 } }),
          ],
          [{ id: "e1", source: "step_1", target: "step_2" }]
        )}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("Step 2"));
    await user.click(screen.getByTitle("workflowEditor.deleteNodeTooltip"));

    expect(screen.queryByText("Step 2")).not.toBeInTheDocument();
    expect(screen.getByText("Step 1")).toBeInTheDocument();
    const last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes).toHaveLength(3);
    expect(last.definition.edges).toHaveLength(0);
  });

  it("does not offer a delete button for the Input node", () => {
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={vi.fn()} onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("workflowEditor.inputNodeTitle"));
    expect(screen.queryByTitle("workflowEditor.deleteNodeTooltip")).not.toBeInTheDocument();
  });

  it("editing an Input node field's name and description updates it and calls onChange", async () => {
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={onChange} onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("workflowEditor.inputNodeTitle"));
    fireEvent.change(screen.getByPlaceholderText("workflowEditor.inputSchemaNamePlaceholder"), {
      target: { value: "employee_id" },
    });

    const last = onChange.mock.calls.at(-1)?.[0];
    const inputNode = last.definition.nodes.find((n: WorkflowNode) => n.id === "input");
    expect(inputNode.input_config.fields[0].name).toBe("employee_id");
  });

  it("does not offer a delete button for the Output node, and picking a source updates output_config", async () => {
    const onChange = vi.fn();
    const outputNode: WorkflowNode = {
      id: "output", type: "output",
      output_config: { source: "" },
      position: { x: 700, y: 100 },
    };
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={{
          name: "Test Workflow", description: "", enabled: false,
          definition: {
            nodes: [makeNode(), outputNode],
            edges: [{ id: "e1", source: "step_1", target: "output" }],
          },
        }}
        onChange={onChange} onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("workflowEditor.outputNodeTitle"));
    expect(screen.queryByTitle("workflowEditor.deleteNodeTooltip")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("workflowEditor.outputSourceLabel"), {
      target: { value: "step_1.result" },
    });

    const last = onChange.mock.calls.at(-1)?.[0];
    const outNode = last.definition.nodes.find((n: WorkflowNode) => n.id === "output");
    expect(outNode.output_config).toEqual({ source: "step_1.result" });
  });

  it("the Output picker offers a JSON-mode agent node's independently-extracted outputs, not just its primary output_var", () => {
    const outputNode: WorkflowNode = {
      id: "output", type: "output",
      output_config: { source: "" },
      position: { x: 700, y: 100 },
    };
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={{
          name: "Test Workflow", description: "", enabled: false,
          definition: {
            nodes: [
              makeNode({
                response_format: "json",
                outputs: [{ name: "summary", description: "" }, { name: "risk_level", description: "" }],
              }),
              outputNode,
            ],
            edges: [{ id: "e1", source: "step_1", target: "output" }],
          },
        }}
        onChange={vi.fn()} onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("workflowEditor.outputNodeTitle"));
    const options = screen.getByLabelText("workflowEditor.outputSourceLabel").querySelectorAll("option");
    const values = Array.from(options).map((o) => (o as HTMLOptionElement).value);
    expect(values).toContain("step_1.risk_level");
    expect(values).toContain("step_1.summary");
  });

  it("editing a Summarize node's instructions updates it and calls onChange", () => {
    const onChange = vi.fn();
    const summarizeNode: WorkflowNode = {
      id: "s1", type: "summarize",
      summarize_config: { instructions: "" },
      position: { x: 400, y: 100 },
    };
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode(), summarizeNode])}
        onChange={onChange} onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("workflowEditor.nodeTypeSummarize"));
    fireEvent.change(screen.getByLabelText("workflowEditor.summarizeInstructionsLabel"), {
      target: { value: "Summarize {{step_1.result}} for the user." },
    });

    const last = onChange.mock.calls.at(-1)?.[0];
    const node = last.definition.nodes.find((n: WorkflowNode) => n.id === "s1");
    expect(node.summarize_config).toEqual({ instructions: "Summarize {{step_1.result}} for the user." });
  });

  it("editing an ask_user node's question, answer type, and options updates it and calls onChange", () => {
    const onChange = vi.fn();
    const askUserNode: WorkflowNode = {
      id: "ask1", type: "ask_user",
      ask_user_config: { question: "", answer_type: "text", options: null },
      position: { x: 400, y: 100 },
    };
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode(), askUserNode])}
        onChange={onChange} onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("ask1"));
    fireEvent.change(screen.getByLabelText("workflowEditor.askUserQuestionLabel"), {
      target: { value: "Which office should we ship to?" },
    });
    fireEvent.change(screen.getByLabelText("workflowEditor.askUserAnswerTypeLabel"), {
      target: { value: "options" },
    });
    fireEvent.click(screen.getByText("workflowEditor.askUserAddOptionLabel"));
    fireEvent.change(screen.getByPlaceholderText("workflowEditor.askUserOptionPlaceholder"), {
      target: { value: "Paris" },
    });

    const last = onChange.mock.calls.at(-1)?.[0];
    const node = last.definition.nodes.find((n: WorkflowNode) => n.id === "ask1");
    expect(node.ask_user_config).toEqual({
      question: "Which office should we ship to?", answer_type: "options", options: ["Paris"],
    });
  });

  it("removing an upstream node makes a downstream node's input source show as invalid", async () => {
    const user = userEvent.setup();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow(
          [
            makeNode({ id: "step_1", label: "Step 1", position: { x: 100, y: 100 } }),
            makeNode({
              id: "step_2",
              label: "Step 2",
              inputs: [{ name: "context", source: "step_1.result", description: "" }],
              position: { x: 400, y: 100 },
            }),
          ],
          [{ id: "e1", source: "step_1", target: "step_2" }]
        )}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("Step 1"));
    await user.click(screen.getByTitle("workflowEditor.deleteNodeTooltip"));

    fireEvent.click(screen.getByText("Step 2"));

    expect(screen.getByText(/invalidSourceHint/)).toBeInTheDocument();
  });

  it("toggling fullscreen switches to the overlay layout, and Escape exits it", async () => {
    const user = userEvent.setup();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );

    expect(screen.queryByRole("dialog", { name: "workflowEditor.workflowDiagramBuilderTitle" })).not.toBeInTheDocument();

    await user.click(screen.getByTitle("workflowEditor.openInFullscreen"));

    expect(screen.queryByRole("dialog", { name: "workflowEditor.workflowDiagramBuilderTitle" })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });

    expect(screen.queryByRole("dialog", { name: "workflowEditor.workflowDiagramBuilderTitle" })).not.toBeInTheDocument();
  });

  it("shows condition state for an outgoing edge in the node panel", () => {
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow(
          [
            makeNode({ id: "step_1", label: "Step 1", position: { x: 100, y: 100 } }),
            makeNode({ id: "step_2", label: "Step 2", position: { x: 400, y: 100 } }),
          ],
          [{
            id: "e1", source: "step_1", target: "step_2",
            condition: { output: "result", operator: "contains", value: "approved" },
          }],
        )}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );

    // step_1 is auto-selected on load (see "auto-selects the first node"
    // test above), so its outgoing connections list is already visible.
    expect(screen.getByText("→ Step 2")).toBeInTheDocument();
    expect(screen.getByText("workflowEditor.conditionSetBadge")).toBeInTheDocument();
  });

  it("clicking an outgoing connection shows the condition panel instead of the node panel", () => {
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow(
          [
            makeNode({ id: "step_1", label: "Step 1", position: { x: 100, y: 100 } }),
            makeNode({ id: "step_2", label: "Step 2", position: { x: 400, y: 100 } }),
          ],
          [{ id: "e1", source: "step_1", target: "step_2" }],
        )}
        onChange={vi.fn()}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("workflowEditor.editConditionButton"));

    expect(screen.getByText("workflowEditor.selectedEdgeTitle")).toBeInTheDocument();
    expect(screen.getByLabelText("workflowEditor.conditionEnableToggle")).toBeInTheDocument();
    expect(screen.queryByText("workflowEditor.selectedNodeTitle")).not.toBeInTheDocument();
  });

  it("lets you add a condition to a selected edge and serializes it via onChange", () => {
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow(
          [
            makeNode({ id: "step_1", label: "Step 1", position: { x: 100, y: 100 } }),
            makeNode({ id: "step_2", label: "Step 2", position: { x: 400, y: 100 } }),
          ],
          [{ id: "e1", source: "step_1", target: "step_2" }],
        )}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("workflowEditor.editConditionButton"));
    fireEvent.click(screen.getByLabelText("workflowEditor.conditionEnableToggle"));
    fireEvent.change(screen.getByLabelText("workflowEditor.conditionValueField"), { target: { value: "approved" } });

    const last = onChange.mock.calls.at(-1)?.[0];
    const edge = last.definition.edges.find((e: WorkflowEdge) => e.id === "e1");
    expect(edge.condition).toEqual({ output: "result", operator: "contains", value: "approved" });
  });

  it("unchecking the condition toggle clears the edge's condition", () => {
    const onChange = vi.fn();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr"
        agentSlug="hr"
        agents={agents}
        workflow={makeWorkflow(
          [
            makeNode({ id: "step_1", label: "Step 1", position: { x: 100, y: 100 } }),
            makeNode({ id: "step_2", label: "Step 2", position: { x: 400, y: 100 } }),
          ],
          [{
            id: "e1", source: "step_1", target: "step_2",
            condition: { output: "result", operator: "contains", value: "approved" },
          }],
        )}
        onChange={onChange}
        onTestRun={vi.fn()}
      />
    );

    fireEvent.click(screen.getByText("workflowEditor.conditionSetBadge"));
    fireEvent.click(screen.getByLabelText("workflowEditor.conditionEnableToggle"));

    const last = onChange.mock.calls.at(-1)?.[0];
    const edge = last.definition.edges.find((e: WorkflowEdge) => e.id === "e1");
    expect(edge.condition).toBeNull();
  });
});

describe("WorkflowDiagramEditor test mode", () => {
  it("defaults to edit mode and hides the run form", () => {
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()])}
        onChange={vi.fn()} onTestRun={vi.fn()}
      />
    );
    expect(screen.queryByText("workflowEditor.testRunButton")).not.toBeInTheDocument();
  });

  it("switching to test mode hides the edit-only toolbar buttons and shows the input form", async () => {
    const user = userEvent.setup();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()], [])}
        onChange={vi.fn()} onTestRun={vi.fn()}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));

    expect(screen.queryByText("workflowEditor.addNode")).not.toBeInTheDocument();
    expect(screen.queryByText("workflowEditor.branch")).not.toBeInTheDocument();
    expect(screen.getByLabelText("query")).toBeInTheDocument();
    expect(screen.getByText("workflowEditor.testRunButton")).toBeInTheDocument();
  });

  it("shows the input's description as a hint under the field", async () => {
    const user = userEvent.setup();
    const workflowWithHint = makeWorkflow([makeNode()], [], [{ name: "query", description: "the topic to research" }]);
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={workflowWithHint} onChange={vi.fn()} onTestRun={vi.fn()}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    expect(screen.getByText("the topic to research")).toBeInTheDocument();
  });

  it("running calls onTestRun with the entered input and shows the final output", async () => {
    const user = userEvent.setup();
    const onTestRun = vi.fn().mockResolvedValue({ output: "final answer", steps: [] });
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()], [])}
        onChange={vi.fn()} onTestRun={onTestRun}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    fireEvent.change(screen.getByLabelText("query"), { target: { value: "hello" } });
    await user.click(screen.getByText("workflowEditor.testRunButton"));

    expect(onTestRun).toHaveBeenCalledWith({ query: "hello" });
    expect(await screen.findByText("final answer")).toBeInTheDocument();
  });

  it("shows an inline question when the test-run pauses, and continuing completes it", async () => {
    const user = userEvent.setup();
    const onTestRun = vi.fn().mockResolvedValue({
      status: "paused",
      output: "",
      steps: [{ node_id: "ask", label: "Ask", status: "ok", prompt: null, output: null, reason: null, duration_ms: 1 }],
      pending_question: { question: "Confirm shipping?", answer_type: "text", options: null },
      continuation_token: "tok123",
    });
    const onTestRunContinue = vi.fn().mockResolvedValue({ status: "completed", output: "yes", steps: [] });
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()], [])}
        onChange={vi.fn()} onTestRun={onTestRun} onTestRunContinue={onTestRunContinue}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    await user.click(screen.getByText("workflowEditor.testRunButton"));

    expect(await screen.findByText("Confirm shipping?")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText("chat.askUserCard.placeholder"), { target: { value: "yes" } });
    await user.click(screen.getByText("chat.askUserCard.send"));

    expect(onTestRunContinue).toHaveBeenCalledWith("tok123", "yes");
    expect(await screen.findByText("yes")).toBeInTheDocument();
  });

  it("clicking a node after running shows that node's trace", async () => {
    const user = userEvent.setup();
    const onTestRun = vi.fn().mockResolvedValue({
      output: "final answer",
      steps: [
        { node_id: "step_1", label: "Step 1", status: "ok", prompt: "the prompt", output: "the output", reason: null, duration_ms: 12 },
      ],
    });
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()], [])}
        onChange={vi.fn()} onTestRun={onTestRun}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    await user.click(screen.getByText("workflowEditor.testRunButton"));
    await screen.findByText("final answer");

    expect(screen.getByText("workflowEditor.testRunClickNodeHint")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Step 1"));

    expect(screen.getByText("the prompt")).toBeInTheDocument();
    expect(screen.getByText("the output")).toBeInTheDocument();
    expect(screen.getByText("workflowEditor.testRunStatusOk")).toBeInTheDocument();
  });

  it("test-mode trace panel shows the HTTP request summary for an http node", async () => {
    const user = userEvent.setup();
    const onTestRun = vi.fn().mockResolvedValue({
      output: "shipped",
      steps: [
        {
          node_id: "fetch", label: "Fetch", status: "ok",
          prompt: "GET https://api.example.com/orders/42",
          output: '{"status":"shipped"}', reason: null, duration_ms: 120,
        },
      ],
    });
    const httpNode: WorkflowNode = {
      id: "fetch",
      type: "http",
      label: "Fetch",
      output_var: "output",
      http_config: {
        method: "GET", url: "https://api.example.com/orders/{{input.order_id}}",
        query_params: [], headers: [], body_type: "none", body: null,
        auth: { type: "none" }, timeout_seconds: 30, outputs: [],
      },
      position: { x: 100, y: 100 },
    };
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([httpNode], [])}
        onChange={vi.fn()} onTestRun={onTestRun}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    await user.click(screen.getByText("workflowEditor.testRunButton"));
    await screen.findByText("shipped");

    fireEvent.click(screen.getByText("Fetch"));

    expect(await screen.findByText("GET https://api.example.com/orders/42")).toBeInTheDocument();
  });

  it("shows an error and lets you retry when the run fails", async () => {
    const user = userEvent.setup();
    const onTestRun = vi.fn().mockRejectedValue(new Error("boom"));
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()], [])}
        onChange={vi.fn()} onTestRun={onTestRun}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    await user.click(screen.getByText("workflowEditor.testRunButton"));

    expect(await screen.findByText("boom")).toBeInTheDocument();
    expect(screen.getByText("workflowEditor.testRunButton")).toBeInTheDocument();
  });

  it("switching back to edit mode clears the trace and restores the edit form", async () => {
    const user = userEvent.setup();
    const onTestRun = vi.fn().mockResolvedValue({ output: "final answer", steps: [] });
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()], [])}
        onChange={vi.fn()} onTestRun={onTestRun}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    await user.click(screen.getByText("workflowEditor.testRunButton"));
    await screen.findByText("final answer");

    await user.click(screen.getByText("workflowEditor.editModeLabel"));
    expect(screen.getByText("workflowEditor.addNode")).toBeInTheDocument();

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    expect(screen.queryByText("final answer")).not.toBeInTheDocument();
    expect(screen.getByText("workflowEditor.testRunButton")).toBeInTheDocument();
  });

  it("shows a status badge on each node after running, keyed by node id", async () => {
    const user = userEvent.setup();
    const onTestRun = vi.fn().mockResolvedValue({
      output: "",
      steps: [
        { node_id: "step_1", label: "Step 1", status: "ok", prompt: "p", output: "o", reason: null, duration_ms: 1 },
        { node_id: "step_2", label: "Step 2", status: "skipped", prompt: null, output: null, reason: "condition not met", duration_ms: 0 },
      ],
    });
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow(
          [
            makeNode({ id: "step_1", label: "Step 1", position: { x: 100, y: 100 } }),
            makeNode({ id: "step_2", label: "Step 2", position: { x: 400, y: 100 } }),
          ],
          [{ id: "e1", source: "step_1", target: "step_2" }],
        )}
        onChange={vi.fn()} onTestRun={onTestRun}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    await user.click(screen.getByText("workflowEditor.testRunButton"));
    await screen.findByText("workflowEditor.testRunClickNodeHint");

    expect(screen.getByTestId("node-status-step_1")).toHaveClass("bg-success");
    expect(screen.getByTestId("node-status-step_2")).toHaveClass("bg-tertiary");
  });

  it("does not show status badges before a run, or in edit mode", async () => {
    const user = userEvent.setup();
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()], [])}
        onChange={vi.fn()} onTestRun={vi.fn()}
      />
    );

    expect(screen.queryByTestId("node-status-step_1")).not.toBeInTheDocument();

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    expect(screen.queryByTestId("node-status-step_1")).not.toBeInTheDocument();
  });

  it("does not leak trace data into the serialized definition passed to onChange", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const onTestRun = vi.fn().mockResolvedValue({
      output: "",
      steps: [{ node_id: "step_1", label: "Step 1", status: "ok", prompt: "p", output: "o", reason: null, duration_ms: 1 }],
    });
    render(
      <WorkflowDiagramEditor
        workflowKey="hr" agentSlug="hr" agents={agents}
        workflow={makeWorkflow([makeNode()], [])}
        onChange={onChange} onTestRun={onTestRun}
      />
    );

    await user.click(screen.getByText("workflowEditor.testModeLabel"));
    await user.click(screen.getByText("workflowEditor.testRunButton"));
    await screen.findByText("workflowEditor.testRunClickNodeHint");

    const last = onChange.mock.calls.at(-1)?.[0];
    expect(last.definition.nodes[0]).not.toHaveProperty("traceStatus");
  });
});

describe("YAML mode", () => {
  it("switching to YAML mode shows the current graph as text", async () => {
    const user = userEvent.setup();
    const workflow = makeWorkflow([makeNode({ id: "step_1", agent_slug: "support" })]);
    render(
      <WorkflowDiagramEditor workflowKey="hr" agentSlug="hr" agents={agents} workflow={workflow} onChange={vi.fn()} onTestRun={vi.fn()} />
    );

    await user.click(screen.getByText("workflowEditor.yamlModeLabel"));

    const textbox = screen.getByRole("textbox") as HTMLTextAreaElement;
    expect(textbox.value).toContain("support");
    expect(textbox.value).toContain("step_1.result");
  });

  it("editing YAML and switching to Canvas applies the change", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const workflow = makeWorkflow([makeNode({ id: "step_1", agent_slug: "support", label: "Original Label" })]);
    render(
      <WorkflowDiagramEditor workflowKey="hr" agentSlug="hr" agents={agents} workflow={workflow} onChange={onChange} onTestRun={vi.fn()} />
    );

    await user.click(screen.getByText("workflowEditor.yamlModeLabel"));
    const textbox = screen.getByRole("textbox");
    fireEvent.change(textbox, {
      target: {
        value: "nodes:\n  - id: step_1\n    type: agent\n    agent_slug: support\n    label: Renamed\noutput: ''\nedges: []",
      },
    });
    await user.click(screen.getByText("workflowEditor.editModeLabel"));

    const lastCall = onChange.mock.calls[onChange.mock.calls.length - 1][0];
    expect(lastCall.definition.nodes[0].label).toBe("Renamed");
  });

  it("invalid YAML blocks switching back to Canvas and shows an error", async () => {
    const user = userEvent.setup();
    const workflow = makeWorkflow([]);
    render(
      <WorkflowDiagramEditor workflowKey="hr" agentSlug="hr" agents={agents} workflow={workflow} onChange={vi.fn()} onTestRun={vi.fn()} />
    );

    await user.click(screen.getByText("workflowEditor.yamlModeLabel"));
    const textbox = screen.getByRole("textbox");
    fireEvent.change(textbox, { target: { value: "nodes: [" } });
    await user.click(screen.getByText("workflowEditor.editModeLabel"));

    expect(await screen.findByText(/Invalid YAML/)).toBeInTheDocument();
    // still in YAML mode -- the Add Node button (edit-mode only) must not be present
    expect(screen.queryByText("workflowEditor.addNode")).not.toBeInTheDocument();
  });

  it("a node's canvas position survives round-tripping through YAML unchanged", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const workflow = makeWorkflow([makeNode({ id: "step_1", agent_slug: "support", position: { x: 777, y: 888 } })]);
    render(
      <WorkflowDiagramEditor workflowKey="hr" agentSlug="hr" agents={agents} workflow={workflow} onChange={onChange} onTestRun={vi.fn()} />
    );

    await user.click(screen.getByText("workflowEditor.yamlModeLabel"));
    await user.click(screen.getByText("workflowEditor.editModeLabel"));

    const lastCall = onChange.mock.calls[onChange.mock.calls.length - 1][0];
    expect(lastCall.definition.nodes[0].position).toEqual({ x: 777, y: 888 });
  });
});
