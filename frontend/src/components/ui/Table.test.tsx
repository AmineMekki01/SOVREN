import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Table, THead, TH, TRow, TCell } from "./Table";

describe("Table", () => {
  it("provides a keyboard-focusable local scroll region without losing table semantics", async () => {
    render(<Table><THead><TH>Email</TH><TH>Role</TH></THead><tbody><TRow>
      <TCell>averylongemail@example.com</TCell><TCell><button>Edit role</button></TCell>
    </TRow></tbody></Table>);
    const scroll = screen.getByRole("region", { name: "table.scrollLabel" });
    expect(screen.getByRole("table").parentElement).toBe(scroll);
    expect(scroll).toHaveClass("overflow-x-auto", "max-w-full");
    const user = userEvent.setup();
    await user.tab();
    expect(scroll).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("button", { name: "Edit role" })).toHaveFocus();
  });
  it("renders headers and row cells", () => {
    render(
      <Table>
        <THead>
          <TH>Agent</TH>
          <TH align="right">Messages</TH>
        </THead>
        <tbody>
          <TRow>
            <TCell>Finance agent</TCell>
            <TCell align="right" numeric>
              18,402
            </TCell>
          </TRow>
        </tbody>
      </Table>
    );

    expect(screen.getByText("Agent")).toBeInTheDocument();
    expect(screen.getByText("Finance agent")).toBeInTheDocument();
    expect(screen.getByText("18,402")).toHaveClass("tabular-nums");
  });
});
