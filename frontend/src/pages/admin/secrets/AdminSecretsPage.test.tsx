import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminSecrets from "./AdminSecretsPage";
import type { Secret, SecretDetail } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listSecrets: vi.fn(),
    createSecret: vi.fn(),
    getSecret: vi.fn(),
    updateSecret: vi.fn(),
    deleteSecret: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeSecret(overrides: Partial<Secret> = {}): Secret {
  return {
    id: "sec-1",
    slug: "jira-main",
    name: "Jira Main",
    secret_type: "jira",
    connector_count: 2,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeSecretDetail(overrides: Partial<SecretDetail> = {}): SecretDetail {
  return {
    ...makeSecret(),
    non_sensitive_credentials: { base_url: "https://acme.atlassian.net", email: "bot@acme.com" },
    ...overrides,
  };
}

describe("AdminSecretsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.listSecrets).mockResolvedValue([]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads and renders existing secrets", async () => {
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    render(<AdminSecrets />);

    expect(await screen.findByText("Jira Main")).toBeInTheDocument();
    expect(screen.getByText(/secrets\.usedByConnectors/)).toBeInTheDocument();
  });

  it("shows the empty state when there are no secrets", async () => {
    render(<AdminSecrets />);

    expect(await screen.findByText("secrets.noSecretsConfigured")).toBeInTheDocument();
  });

  it("shows an error banner instead of the empty state when the initial load fails", async () => {
    vi.mocked(api.listSecrets).mockRejectedValue(new Error("Network error"));
    render(<AdminSecrets />);

    expect(await screen.findByText("Network error")).toBeInTheDocument();
    expect(screen.queryByText("secrets.noSecretsConfigured")).not.toBeInTheDocument();
  });

  it("falls back to the loadFailed copy when the error has no message", async () => {
    vi.mocked(api.listSecrets).mockRejectedValue({});
    render(<AdminSecrets />);

    expect(await screen.findByText("secrets.loadFailed")).toBeInTheDocument();
  });

  it("clicking retry after a failed load re-fetches and clears the error", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets)
      .mockRejectedValueOnce(new Error("Network error"))
      .mockResolvedValueOnce([makeSecret()]);
    render(<AdminSecrets />);

    await screen.findByText("Network error");
    await user.click(screen.getByText("secrets.retry"));

    expect(await screen.findByText("Jira Main")).toBeInTheDocument();
    expect(screen.queryByText("Network error")).not.toBeInTheDocument();
  });

  it("shows a loading spinner while secrets are loading", () => {
    vi.mocked(api.listSecrets).mockReturnValue(new Promise(() => {}));
    render(<AdminSecrets />);

    expect(screen.getByText("secrets.loadingSecrets")).toBeInTheDocument();
  });

  it("shows the schema-driven credential fields for the default (jira) secret type", async () => {
    const user = userEvent.setup();
    render(<AdminSecrets />);

    await screen.findByText("secrets.noSecretsConfigured");
    await user.click(screen.getByText("secrets.addSecret"));

    expect(screen.getByLabelText("Base URL")).toBeInTheDocument();
    expect(screen.getByLabelText("Account Email")).toBeInTheDocument();
    expect(screen.getByLabelText("API Token")).toBeInTheDocument();
  });

  it("marks optional schema fields in the accessible label, and required ones without a suffix", async () => {
    const user = userEvent.setup();
    render(<AdminSecrets />);

    await screen.findByText("secrets.noSecretsConfigured");
    await user.click(screen.getByText("secrets.addSecret"));
    await user.selectOptions(screen.getByDisplayValue("Jira"), "s3");

    expect(screen.getByLabelText("Access Key ID")).toBeInTheDocument();
    expect(screen.getByLabelText(/Region secrets\.optional/)).toBeInTheDocument();
  });

  it("creating a secret builds credentials from the filled schema fields and calls createSecret", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createSecret).mockResolvedValue(makeSecret());
    render(<AdminSecrets />);

    await screen.findByText("secrets.noSecretsConfigured");
    await user.click(screen.getByText("secrets.addSecret"));
    await user.type(screen.getByPlaceholderText("secrets.slugPlaceholder"), "jira-main");
    await user.type(screen.getByPlaceholderText("secrets.namePlaceholder"), "Jira Main");
    await user.type(screen.getByLabelText("Base URL"), "https://acme.atlassian.net");
    await user.type(screen.getByLabelText("API Token"), "tok-123");
    await user.click(screen.getByText("secrets.saveSecret"));

    await waitFor(() =>
      expect(api.createSecret).toHaveBeenCalledWith({
        slug: "jira-main",
        name: "Jira Main",
        secret_type: "jira",
        credentials: { base_url: "https://acme.atlassian.net", api_token: "tok-123" },
      })
    );
  });

  it("switching to the custom secret type shows freeform key/value fields, and building credentials from them", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createSecret).mockResolvedValue(makeSecret({ secret_type: "custom" }));
    render(<AdminSecrets />);

    await screen.findByText("secrets.noSecretsConfigured");
    await user.click(screen.getByText("secrets.addSecret"));
    await user.selectOptions(screen.getByDisplayValue("Jira"), "custom");
    await user.click(screen.getByText("secrets.addField"));
    await user.type(screen.getByLabelText("secrets.key"), "webhook_url");
    await user.type(screen.getByLabelText("secrets.value"), "https://hooks.example.com");
    await user.type(screen.getByPlaceholderText("secrets.slugPlaceholder"), "custom-hook");
    await user.type(screen.getByPlaceholderText("secrets.namePlaceholder"), "Custom Hook");
    await user.click(screen.getByText("secrets.saveSecret"));

    await waitFor(() =>
      expect(api.createSecret).toHaveBeenCalledWith({
        slug: "custom-hook",
        name: "Custom Hook",
        secret_type: "custom",
        credentials: { webhook_url: "https://hooks.example.com" },
      })
    );
  });

  it("removing a custom field row drops it before creating", async () => {
    const user = userEvent.setup();
    render(<AdminSecrets />);

    await screen.findByText("secrets.noSecretsConfigured");
    await user.click(screen.getByText("secrets.addSecret"));
    await user.selectOptions(screen.getByDisplayValue("Jira"), "custom");
    await user.click(screen.getByText("secrets.addField"));

    expect(screen.getByLabelText("secrets.key")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "secrets.removeField" }));

    expect(screen.queryByLabelText("secrets.key")).not.toBeInTheDocument();
  });

  it("shows an error message when creating a secret fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createSecret).mockRejectedValue(new Error("Slug already exists"));
    render(<AdminSecrets />);

    await screen.findByText("secrets.noSecretsConfigured");
    await user.click(screen.getByText("secrets.addSecret"));
    await user.type(screen.getByPlaceholderText("secrets.slugPlaceholder"), "dup");
    await user.type(screen.getByPlaceholderText("secrets.namePlaceholder"), "Dup");
    await user.click(screen.getByText("secrets.saveSecret"));

    expect(await screen.findByText("Slug already exists")).toBeInTheDocument();
  });

  it("clicking edit fetches the secret detail and pre-fills the edit form", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    vi.mocked(api.getSecret).mockResolvedValue(makeSecretDetail());
    render(<AdminSecrets />);

    await user.click(await screen.findByTitle("secrets.edit"));

    expect(api.getSecret).toHaveBeenCalledWith("jira-main");
    expect(await screen.findByDisplayValue("Jira Main")).toBeInTheDocument();
    expect(screen.getByDisplayValue("https://acme.atlassian.net")).toBeInTheDocument();
  });

  it("shows an error banner and does not open the edit form when fetching secret detail fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    vi.mocked(api.getSecret).mockRejectedValue(new Error("Secret not found"));
    render(<AdminSecrets />);

    await user.click(await screen.findByTitle("secrets.edit"));

    expect(await screen.findByText("Secret not found")).toBeInTheDocument();
    expect(screen.queryByDisplayValue("Jira Main")).not.toBeInTheDocument();
  });

  it("saving an edit calls updateSecret with the built credentials", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    vi.mocked(api.getSecret).mockResolvedValue(makeSecretDetail());
    vi.mocked(api.updateSecret).mockResolvedValue(makeSecret({ name: "Jira Renamed" }));
    render(<AdminSecrets />);

    await user.click(await screen.findByTitle("secrets.edit"));
    const nameInput = await screen.findByDisplayValue("Jira Main");
    await user.clear(nameInput);
    await user.type(nameInput, "Jira Renamed");
    await user.click(screen.getByText("secrets.saveChanges"));

    await waitFor(() =>
      expect(api.updateSecret).toHaveBeenCalledWith("jira-main", {
        name: "Jira Renamed",
        credentials: { base_url: "https://acme.atlassian.net", email: "bot@acme.com" },
      })
    );
  });

  it("canceling an edit exits edit mode without saving", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    vi.mocked(api.getSecret).mockResolvedValue(makeSecretDetail());
    render(<AdminSecrets />);

    await user.click(await screen.findByTitle("secrets.edit"));
    await screen.findByDisplayValue("Jira Main");
    await user.click(screen.getByText("secrets.editing").closest("div")!.querySelector("button")!);

    expect(api.updateSecret).not.toHaveBeenCalled();
    expect(screen.queryByDisplayValue("Jira Main")).not.toBeInTheDocument();
  });

  it("deleting a secret confirms and calls deleteSecret", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    vi.mocked(api.deleteSecret).mockResolvedValue(undefined);
    render(<AdminSecrets />);

    await user.click(await screen.findByTitle("secrets.delete"));

    expect(window.confirm).toHaveBeenCalled();
    await waitFor(() => expect(api.deleteSecret).toHaveBeenCalledWith("jira-main"));
  });

  it("shows an error message when deleting a secret fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listSecrets).mockResolvedValue([makeSecret()]);
    vi.mocked(api.deleteSecret).mockRejectedValue(new Error("Secret is in use"));
    render(<AdminSecrets />);

    await user.click(await screen.findByTitle("secrets.delete"));

    expect(await screen.findByText("Secret is in use")).toBeInTheDocument();
  });
});
