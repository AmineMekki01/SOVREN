import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import CreateAgentPanel from "./CreateAgentPanel";
import type { AgentSettingCreate, DbUser, ModelOption } from "@/lib/api";

function makeAgent(overrides: Partial<AgentSettingCreate> = {}): AgentSettingCreate {
  return {
    slug: "",
    name: "",
    description: "",
    system_prompt: "",
    created_by: "",
    llm_model: "",
    ...overrides,
  };
}

function makeUser(overrides: Partial<DbUser> = {}): DbUser {
  return {
    id: "user-1",
    email: "jane@example.com",
    first_name: "Jane",
    last_name: "Doe",
    occupation: null,
    role: "user",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeModel(overrides: Partial<ModelOption> = {}): ModelOption {
  return {
    name: "gpt-mini",
    provider: "openai",
    label: "GPT Mini",
    jurisdiction: "US",
    deep_research_allowed: true,
    context_window: 128_000,
    max_output_tokens: 16_000,
    selectable: true,
    cost_estimate: null,
    ...overrides,
  };
}

function baseProps(overrides: Partial<ComponentProps<typeof CreateAgentPanel>> = {}) {
  return {
    open: true,
    onClose: vi.fn(),
    agent: makeAgent(),
    onChange: vi.fn(),
    onCreate: vi.fn(),
    creating: false,
    users: [] as DbUser[],
    models: [] as ModelOption[],
    currentUserEmail: "admin@example.com",
    error: null as string | null,
    onClearError: vi.fn(),
    ...overrides,
  };
}

describe("CreateAgentPanel", () => {
  it("renders nothing when closed", () => {
    const { container } = render(<CreateAgentPanel {...baseProps({ open: false })} />);

    expect(container).toBeEmptyDOMElement();
  });

  it("renders the form with the given agent values when open", () => {
    render(
      <CreateAgentPanel
        {...baseProps({ agent: makeAgent({ slug: "hr-bot", name: "HR Bot", description: "Handles HR" }) })}
      />
    );

    expect(screen.getByDisplayValue("hr-bot")).toBeInTheDocument();
    expect(screen.getByDisplayValue("HR Bot")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Handles HR")).toBeInTheDocument();
  });

  it("typing in the slug field calls onChange with the updated slug", () => {
    const onChange = vi.fn();
    render(<CreateAgentPanel {...baseProps({ onChange })} />);

    fireEvent.change(screen.getByPlaceholderText("createAgentPanel.slugPlaceholder"), {
      target: { value: "support-bot" },
    });

    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ slug: "support-bot" }));
  });

  it("typing in the name field calls onChange with the updated name", () => {
    const onChange = vi.fn();
    render(<CreateAgentPanel {...baseProps({ onChange })} />);

    fireEvent.change(screen.getByPlaceholderText("createAgentPanel.namePlaceholder"), {
      target: { value: "Support Bot" },
    });

    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ name: "Support Bot" }));
  });

  it("selecting an owner from the dropdown calls onChange with created_by", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<CreateAgentPanel {...baseProps({ onChange, users: [makeUser()] })} />);

    await user.selectOptions(
      screen.getByDisplayValue("createAgentPanel.useCurrentAdminAsOwner"),
      "jane@example.com"
    );

    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ created_by: "jane@example.com" }));
  });

  it("groups models by provider and selecting one calls onChange with llm_model", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      <CreateAgentPanel
        {...baseProps({
          onChange,
          models: [makeModel({ name: "gpt-mini", provider: "openai", label: "GPT Mini" }), makeModel({ name: "claude-x", provider: "anthropic", label: "Claude X" })],
        })}
      />
    );

    const select = screen.getByDisplayValue("GPT Mini");
    expect(select.closest("select")?.querySelectorAll("optgroup").length).toBe(2);

    await user.selectOptions(select, "claude-x");

    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ llm_model: "claude-x" }));
  });

  it("shows an error message when error is set", () => {
    render(<CreateAgentPanel {...baseProps({ error: "Slug already exists" })} />);

    expect(screen.getByText("Slug already exists")).toBeInTheDocument();
  });

  it("does not show an error banner when error is null", () => {
    render(<CreateAgentPanel {...baseProps({ error: null })} />);

    expect(screen.queryByText(/already exists/)).not.toBeInTheDocument();
  });

  it("clicking cancel calls onClose and onClearError", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const onClearError = vi.fn();
    render(<CreateAgentPanel {...baseProps({ onClose, onClearError })} />);

    await user.click(screen.getByText("simpleModals.cancel"));

    expect(onClose).toHaveBeenCalled();
    expect(onClearError).toHaveBeenCalled();
  });

  it("clicking create calls onCreate, and the button is disabled while creating", async () => {
    const user = userEvent.setup();
    const onCreate = vi.fn();
    const { rerender } = render(<CreateAgentPanel {...baseProps({ onCreate, creating: false })} />);

    await user.click(screen.getByText("createAgentPanel.createAgent"));
    expect(onCreate).toHaveBeenCalled();

    rerender(<CreateAgentPanel {...baseProps({ onCreate, creating: true })} />);
    expect(screen.getByText("createAgentPanel.creating").closest("button")).toBeDisabled();
  });

  it("pressing Escape while open calls onClose", () => {
    const onClose = vi.fn();
    render(<CreateAgentPanel {...baseProps({ onClose })} />);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onClose).toHaveBeenCalled();
  });
});
