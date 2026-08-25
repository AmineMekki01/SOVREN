import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import RichTextBody from "./RichTextBody";

describe("RichTextBody", () => {
  it("renders bold and list formatting, and strips inline style", () => {
    render(
      <RichTextBody>
        {'<p style="text-align: center"><strong>Legal Agent</strong> is live</p><ul><li>Reviews contracts</li></ul>'}
      </RichTextBody>
    );

    const strong = screen.getByText("Legal Agent");
    expect(strong.tagName).toBe("STRONG");
    expect(strong.closest("p")).not.toHaveAttribute("style");
    expect(screen.getByText("Reviews contracts").tagName).toBe("LI");
  });

  it("strips script tags and event handler attributes", () => {
    render(<RichTextBody>{'<p onclick="window.__pwned = true">hi<script>window.__pwned2 = true</script></p>'}</RichTextBody>);

    expect((window as any).__pwned).toBeUndefined();
    expect((window as any).__pwned2).toBeUndefined();
    expect(document.querySelector("script")).not.toBeInTheDocument();
    expect(screen.getByText("hi")).not.toHaveAttribute("onclick");
  });
});
