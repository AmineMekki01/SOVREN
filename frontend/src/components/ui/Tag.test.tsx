import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import Tag from "./Tag";

describe("Tag", () => {
  it("renders its children", () => {
    render(<Tag>Published v7</Tag>);

    expect(screen.getByText("Published v7")).toBeInTheDocument();
  });

  it("applies the danger variant class", () => {
    render(<Tag variant="danger">Access denied</Tag>);

    expect(screen.getByText("Access denied")).toHaveClass("text-danger");
  });
});
