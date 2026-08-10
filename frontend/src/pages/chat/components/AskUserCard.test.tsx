import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import AskUserCard from "./AskUserCard";

describe("AskUserCard", () => {
  it("renders option buttons and calls onSubmit with the chosen option", () => {
    const onSubmit = vi.fn();
    render(
      <AskUserCard
        question="Which office?" answerType="options" options={["Paris", "Berlin"]}
        answer={null} onSubmit={onSubmit} disabled={false}
      />,
    );
    fireEvent.click(screen.getByText("Paris"));
    expect(onSubmit).toHaveBeenCalledWith("Paris");
  });

  it("renders a text input and send button for free-text questions", () => {
    const onSubmit = vi.fn();
    render(
      <AskUserCard
        question="Anything else?" answerType="text" options={null}
        answer={null} onSubmit={onSubmit} disabled={false}
      />,
    );
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "All good" } });
    fireEvent.click(screen.getByRole("button"));
    expect(onSubmit).toHaveBeenCalledWith("All good");
  });

  it("shows the question and the chosen answer, not just the answer, once answered", () => {
    render(
      <AskUserCard
        question="Which office?" answerType="options" options={["Paris", "Berlin"]}
        answer="Paris" onSubmit={vi.fn()} disabled={false}
      />,
    );
    expect(screen.getByText("Which office?")).toBeInTheDocument();
    expect(screen.getByText("Paris")).toBeInTheDocument();
    // unchosen options don't render once answered -- only the question and answer remain
    expect(screen.queryByText("Berlin")).not.toBeInTheDocument();
  });

  it("disables option buttons once one has been clicked, before the answer prop updates", () => {
    render(
      <AskUserCard
        question="Which office?" answerType="options" options={["Paris", "Berlin"]}
        answer={null} onSubmit={vi.fn()} disabled={false}
      />,
    );
    fireEvent.click(screen.getByText("Paris"));
    expect(screen.getByText("Berlin").closest("button")).toBeDisabled();
  });

  it("disables the free-text send button until there is input", () => {
    render(
      <AskUserCard
        question="Anything else?" answerType="text" options={null}
        answer={null} onSubmit={vi.fn()} disabled={false}
      />,
    );
    expect(screen.getByRole("button")).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "yes" } });
    expect(screen.getByRole("button")).not.toBeDisabled();
  });

  it("disables everything when the disabled prop is true", () => {
    render(
      <AskUserCard
        question="Which office?" answerType="options" options={["Paris"]}
        answer={null} onSubmit={vi.fn()} disabled={true}
      />,
    );
    expect(screen.getByText("Paris").closest("button")).toBeDisabled();
  });
});
