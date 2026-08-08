import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import Button from "./Button";

describe("Button", () => {
  it("renders its label", () => {
    render(<Button>Save draft</Button>);

    expect(screen.getByRole("button", { name: "Save draft" })).toBeInTheDocument();
  });

  it("is disabled when the disabled prop is set", () => {
    render(<Button disabled>Publish</Button>);

    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();
  });

  it("sizes icon-only buttons squarely", () => {
    render(
      <Button icon aria-label="Close">
        x
      </Button>
    );

    expect(screen.getByRole("button", { name: "Close" })).toHaveClass("w-9");
  });
});
