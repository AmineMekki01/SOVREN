import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Bot } from "lucide-react";
import PageHeader from "./PageHeader";

describe("PageHeader", () => {
  it("renders the title", () => {
    render(<PageHeader title="Agents" />);

    expect(screen.getByText("Agents")).toBeInTheDocument();
  });

  it("renders the eyebrow breadcrumb when given", () => {
    render(<PageHeader title="Finance agent" eyebrow="Agents / Finance agent" />);

    expect(screen.getByText("Agents / Finance agent")).toBeInTheDocument();
  });

  it("renders the icon when given", () => {
    const { container } = render(<PageHeader title="Agents" icon={Bot} />);

    expect(container.querySelector("svg")).toBeInTheDocument();
  });

  it("renders children as trailing actions", () => {
    render(
      <PageHeader title="Agents">
        <button>Create</button>
      </PageHeader>
    );

    expect(screen.getByText("Create")).toBeInTheDocument();
  });
});
