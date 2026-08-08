import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import StatCard from "./StatCard";

describe("StatCard", () => {
  it("renders the label, value and hint", () => {
    render(<StatCard label="Messages" value="76,463" hint="+12% on prior 30 days" />);

    expect(screen.getByText("Messages")).toBeInTheDocument();
    expect(screen.getByText("76,463")).toBeInTheDocument();
    expect(screen.getByText("+12% on prior 30 days")).toBeInTheDocument();
  });

  it("uses the brand color when accent is set", () => {
    render(<StatCard label="Over budget" value="2 users" accent />);

    expect(screen.getByText("2 users")).toHaveClass("text-brand");
  });
});
