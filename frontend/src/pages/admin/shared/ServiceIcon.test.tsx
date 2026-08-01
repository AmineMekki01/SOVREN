import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import ServiceIcon from "./ServiceIcon";

describe("ServiceIcon", () => {
  it("renders an img with the mapped icon path for a known type", () => {
    const { container } = render(<ServiceIcon type="notion" />);

    const img = container.querySelector("img");
    expect(img).toHaveAttribute("src", "/icons/notion.svg");
    expect(img).toHaveAttribute("alt", "notion");
  });

  it("matches known types case-insensitively", () => {
    const { container } = render(<ServiceIcon type="JIRA" />);

    expect(container.querySelector("img")).toHaveAttribute("src", "/icons/jira.svg");
  });

  it("falls back to a generic file icon for an unknown type", () => {
    const { container } = render(<ServiceIcon type="unknown-service" />);

    expect(container.querySelector("img")).not.toBeInTheDocument();
    expect(container.querySelector("svg")).toBeInTheDocument();
  });

  it("applies the given size to the img element", () => {
    const { container } = render(<ServiceIcon type="s3" size={40} />);

    const img = container.querySelector("img");
    expect(img).toHaveAttribute("width", "40");
    expect(img).toHaveAttribute("height", "40");
  });
});
