import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import Field from "./Field";

describe("Field", () => {
  it("renders the label and children", () => {
    render(
      <Field label="Display name">
        <input />
      </Field>
    );

    expect(screen.getByText("Display name")).toBeInTheDocument();
    expect(screen.getByRole("textbox")).toBeInTheDocument();
  });

  it("prefers the error message over the hint when both are given", () => {
    render(
      <Field label="Slug" hint="Lowercase, no spaces" error="Slug already taken">
        <input />
      </Field>
    );

    expect(screen.getByText("Slug already taken")).toBeInTheDocument();
    expect(screen.queryByText("Lowercase, no spaces")).not.toBeInTheDocument();
  });
});
