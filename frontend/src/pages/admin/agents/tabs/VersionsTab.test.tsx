import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import VersionsTab from "./VersionsTab";
import type { AgentVersion } from "@/lib/api";

function makeVersion(overrides: Partial<AgentVersion> = {}): AgentVersion {
  return {
    id: "v1-id",
    agent_settings_id: "agent-1",
    version_number: 1,
    notes: "Initial",
    created_by: "admin@example.com",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("VersionsTab", () => {
  it("renders the empty state when there are no versions", () => {
    render(
      <VersionsTab versions={[]} publishedVersionId={null} restoring={false} onViewVersion={vi.fn()} onRestoreVersion={vi.fn()} />
    );
    expect(screen.getByText("versionsTab.noVersions")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("renders a table row with the version's data", () => {
    const version = makeVersion();
    render(
      <VersionsTab versions={[version]} publishedVersionId={null} restoring={false} onViewVersion={vi.fn()} onRestoreVersion={vi.fn()} />
    );

    expect(screen.getByText("v1")).toBeInTheDocument();
    expect(screen.getByText("admin@example.com")).toBeInTheDocument();
    expect(screen.getByText("Initial")).toBeInTheDocument();
  });

  it("marks the version matching publishedVersionId as live, and no others", () => {
    const versions = [makeVersion({ id: "v1-id", version_number: 1 }), makeVersion({ id: "v2-id", version_number: 2 })];
    render(
      <VersionsTab
        versions={versions}
        publishedVersionId="v2-id"
        restoring={false}
        onViewVersion={vi.fn()}
        onRestoreVersion={vi.fn()}
      />
    );

    const rows = screen.getAllByRole("row").slice(1); // skip header row
    expect(within(rows[0]).queryByText("versionsTab.live")).not.toBeInTheDocument();
    expect(within(rows[1]).getByText("versionsTab.live")).toBeInTheDocument();
  });

  it("shows no live badge when no version is published", () => {
    const version = makeVersion({ id: "v1-id" });
    render(
      <VersionsTab versions={[version]} publishedVersionId={null} restoring={false} onViewVersion={vi.fn()} onRestoreVersion={vi.fn()} />
    );

    expect(screen.queryByText("versionsTab.live")).not.toBeInTheDocument();
  });

  it("clicking the version number or the View button both call onViewVersion with that version's id", async () => {
    const user = userEvent.setup();
    const onViewVersion = vi.fn();
    const version = makeVersion({ id: "v1-id" });
    render(
      <VersionsTab versions={[version]} publishedVersionId={null} restoring={false} onViewVersion={onViewVersion} onRestoreVersion={vi.fn()} />
    );

    await user.click(screen.getByRole("button", { name: "v1" }));
    expect(onViewVersion).toHaveBeenCalledWith("v1-id");

    await user.click(screen.getByRole("button", { name: "versionsTab.view" }));
    expect(onViewVersion).toHaveBeenCalledTimes(2);
    expect(onViewVersion).toHaveBeenLastCalledWith("v1-id");
  });

  it("clicking Restore calls onRestoreVersion, and Restore is disabled while restoring", async () => {
    const user = userEvent.setup();
    const onRestoreVersion = vi.fn();
    const version = makeVersion({ id: "v1-id" });
    const { rerender } = render(
      <VersionsTab versions={[version]} publishedVersionId={null} restoring={false} onViewVersion={vi.fn()} onRestoreVersion={onRestoreVersion} />
    );

    await user.click(screen.getByRole("button", { name: "versionsTab.restore" }));
    expect(onRestoreVersion).toHaveBeenCalledWith("v1-id");

    rerender(
      <VersionsTab versions={[version]} publishedVersionId={null} restoring={true} onViewVersion={vi.fn()} onRestoreVersion={onRestoreVersion} />
    );
    expect(screen.getByRole("button", { name: "versionsTab.restore" })).toBeDisabled();
  });
});
