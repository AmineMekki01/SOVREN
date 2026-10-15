import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ChatAnnouncements from "./ChatAnnouncements";

describe("Chat announcements", () => {
  it("announces generation and completion without reading tokens or replaying conversation history", () => {
    const { rerender } = render(<ChatAnnouncements busy={false} conversationId="one" />);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    rerender(<ChatAnnouncements busy conversationId="one" />);
    expect(screen.getByRole("status")).toHaveTextContent("a11y.responseStarted");
    rerender(<ChatAnnouncements busy={false} conversationId="one" />);
    expect(screen.getByRole("status")).toHaveTextContent("a11y.responseComplete");
    rerender(<ChatAnnouncements busy={false} conversationId="two" />);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });
  it("announces errors assertively and distinguishes stopped responses", () => {
    const { rerender } = render(<ChatAnnouncements busy conversationId="one" />);
    rerender(<ChatAnnouncements busy={false} conversationId="one" error="Connection lost" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Connection lost");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    rerender(<ChatAnnouncements busy conversationId="one" />);
    rerender(<ChatAnnouncements busy={false} conversationId="one" stopped />);
    expect(screen.getByRole("status")).toHaveTextContent("a11y.responseStopped");
  });
});
