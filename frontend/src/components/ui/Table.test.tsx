import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Table, THead, TH, TRow, TCell } from "./Table";

describe("Table", () => {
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
