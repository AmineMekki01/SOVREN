import { afterEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { useWorkspaceViewport } from "./useWorkspaceViewport";

function Workspace() { return <div ref={useWorkspaceViewport()} data-testid="workspace"><textarea aria-label="Message" /></div>; }

describe("workspace keyboard viewport", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("follows keyboard resize and scrolling and removes listeners on unmount", () => {
    const viewport = Object.assign(new EventTarget(), { height: 568, offsetTop: 0, scale: 1 });
    const remove = vi.spyOn(viewport, "removeEventListener");
    vi.stubGlobal("visualViewport", viewport);
    const { unmount } = render(<Workspace />);
    const workspace = screen.getByTestId("workspace");
    expect(workspace.style.getPropertyValue("--workspace-height")).toBe("568px");
    act(() => { viewport.height = 280; viewport.offsetTop = 30; viewport.dispatchEvent(new Event("resize")); });
    expect(workspace.style.getPropertyValue("--workspace-height")).toBe("280px");
    expect(workspace.style.getPropertyValue("--workspace-top")).toBe("30px");
    act(() => { viewport.height = 568; viewport.offsetTop = 0; viewport.dispatchEvent(new Event("scroll")); });
    expect(workspace.style.getPropertyValue("--workspace-height")).toBe("568px");
    unmount();
    expect(remove).toHaveBeenCalledWith("resize", expect.any(Function));
    expect(remove).toHaveBeenCalledWith("scroll", expect.any(Function));
  });

  it("preserves browser pinch zoom instead of resizing the layout to it", () => {
    vi.stubGlobal("visualViewport", Object.assign(new EventTarget(), { height: 284, offsetTop: 0, scale: 2 }));
    render(<Workspace />);
    expect(screen.getByTestId("workspace").style.getPropertyValue("--workspace-height")).toBe("");
  });
});
