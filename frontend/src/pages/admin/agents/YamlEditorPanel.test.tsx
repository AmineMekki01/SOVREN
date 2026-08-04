import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import YamlEditorPanel from "./YamlEditorPanel";

describe("YamlEditorPanel", () => {
  it("renders the given value", () => {
    const { container } = render(
      <YamlEditorPanel value={"nodes: []\nedges: []\noutput: ''"} onChange={vi.fn()} />
    );
    expect(container.querySelector(".cm-content")?.textContent).toContain("nodes:");
  });

  it("shows an error banner when error is set", () => {
    render(<YamlEditorPanel value="" onChange={vi.fn()} error="Invalid YAML: bad indent" />);
    expect(screen.getByText("Invalid YAML: bad indent")).toBeInTheDocument();
  });

  it("renders no error banner when error is not set", () => {
    render(<YamlEditorPanel value="" onChange={vi.fn()} />);
    expect(screen.queryByText(/Invalid YAML/)).not.toBeInTheDocument();
  });
});
