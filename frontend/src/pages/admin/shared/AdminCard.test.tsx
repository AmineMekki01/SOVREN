import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import AdminCard from "./AdminCard";

describe("AdminCard", () => {
  it("always renders its children", () => {
    render(<AdminCard>Card body</AdminCard>);

    expect(screen.getByText("Card body")).toBeInTheDocument();
  });

  it("does not render a header row when there is no title or icon", () => {
    const { container } = render(<AdminCard>Card body</AdminCard>);

    expect(container.querySelector("h2")).not.toBeInTheDocument();
  });

  it("renders the title and description when given", () => {
    render(
      <AdminCard title="Usage" description="Last 30 days">
        Card body
      </AdminCard>
    );

    expect(screen.getByText("Usage")).toBeInTheDocument();
    expect(screen.getByText("Last 30 days")).toBeInTheDocument();
  });

  it("renders the icon alongside the title", () => {
    render(
      <AdminCard title="Usage" icon={<span data-testid="my-icon" />}>
        Card body
      </AdminCard>
    );

    expect(screen.getByTestId("my-icon")).toBeInTheDocument();
  });

  it("applies the padding class for each padding size", () => {
    const { container: sm } = render(<AdminCard padding="sm">Body</AdminCard>);
    const { container: lg } = render(<AdminCard padding="lg">Body</AdminCard>);

    expect(sm.firstElementChild).toHaveClass("p-4");
    expect(lg.firstElementChild).toHaveClass("p-6");
  });
});
