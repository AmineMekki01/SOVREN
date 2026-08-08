import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import Card from "./Card";

describe("Card", () => {
  it("always renders its children", () => {
    render(<Card>Card body</Card>);

    expect(screen.getByText("Card body")).toBeInTheDocument();
  });

  it("does not render a header row when there is no title or icon", () => {
    const { container } = render(<Card>Card body</Card>);

    expect(container.querySelector("h2")).not.toBeInTheDocument();
  });

  it("applies the padding class for each padding size", () => {
    const { container: sm } = render(<Card padding="sm">Body</Card>);
    const { container: lg } = render(<Card padding="lg">Body</Card>);

    expect(sm.firstElementChild).toHaveClass("p-4");
    expect(lg.firstElementChild).toHaveClass("p-6");
  });
});
