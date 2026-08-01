import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import AgentIcon from "./AgentIcon";

describe("AgentIcon", () => {
  it("renders a heart-pulse icon for hr, case-insensitively", () => {
    const { container } = render(<AgentIcon slug="HR" />);
    expect(container.querySelector("svg")).toHaveClass("text-danger");
  });

  it("renders a bot icon for it", () => {
    const { container } = render(<AgentIcon slug="it" />);
    expect(container.querySelector("svg")).toHaveClass("text-brand");
  });

  it("renders a briefcase icon for any other slug", () => {
    const { container } = render(<AgentIcon slug="finance" />);
    expect(container.querySelector("svg")).toHaveClass("text-tertiary");
  });

  it("applies the given size", () => {
    const { container } = render(<AgentIcon slug="hr" size={40} />);
    expect(container.querySelector("svg")).toHaveStyle({ width: "40px", height: "40px" });
  });
});
