import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Bot } from "lucide-react";
import AdminPageHeader from "./AdminPageHeader";

describe("AdminPageHeader", () => {
  it("renders the title", () => {
    render(<AdminPageHeader title="Agents" />);

    expect(screen.getByText("Agents")).toBeInTheDocument();
  });

  it("renders the description when given", () => {
    render(<AdminPageHeader title="Agents" description="Manage your agents" />);

    expect(screen.getByText("Manage your agents")).toBeInTheDocument();
  });

  it("does not render a description when none is given", () => {
    const { container } = render(<AdminPageHeader title="Agents" />);

    expect(container.querySelector("p")).not.toBeInTheDocument();
  });

  it("renders the icon when given", () => {
    const { container } = render(<AdminPageHeader title="Agents" icon={Bot} />);

    expect(container.querySelector("svg")).toBeInTheDocument();
  });

  it("does not render an icon wrapper when no icon is given", () => {
    const { container } = render(<AdminPageHeader title="Agents" />);

    expect(container.querySelector("svg")).not.toBeInTheDocument();
  });

  it("renders children as trailing actions", () => {
    render(
      <AdminPageHeader title="Agents">
        <button>Create</button>
      </AdminPageHeader>
    );

    expect(screen.getByText("Create")).toBeInTheDocument();
  });
});
