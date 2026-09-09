import { useEffect, useState } from "react";

type Action = {
  id: string;
  label: string;
  icon: string;
  hint: string;
};

// Four slices arranged at 12, 3, 6, 9 o'clock. Adding a fifth/sixth would
// recompute the angle math below — keep it a power-friendly count for now.
const ACTIONS: Action[] = [
  { id: "new-chat", label: "New Chat", icon: "+", hint: "Start a fresh conversation" },
  { id: "screenshot", label: "Capture & Ask", icon: "⊠", hint: "Grab the screen, ask about it" },
  { id: "focus", label: "Show Sovren", icon: "◉", hint: "Bring the main window forward" },
  { id: "quit", label: "Quit", icon: "×", hint: "Exit Sovren" },
];

const RADIUS = 110;

export function Overlay() {
  const [hovered, setHovered] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        (window as any).overlayAPI?.sendAction("dismiss");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const handleClick = (id: string) => {
    (window as any).overlayAPI?.sendAction(id);
  };

  return (
    <div className="wheel">
      <div className="wheel-core">
        <span className="wheel-core-label">Sovren</span>
      </div>
      {ACTIONS.map((action, i) => {
        const angle = (i / ACTIONS.length) * 2 * Math.PI - Math.PI / 2;
        const x = Math.cos(angle) * RADIUS;
        const y = Math.sin(angle) * RADIUS;
        const isHovered = hovered === action.id;
        return (
          <button
            key={action.id}
            className={`wheel-slice ${isHovered ? "hovered" : ""}`}
            style={{ transform: `translate(${x}px, ${y}px)` }}
            onMouseEnter={() => setHovered(action.id)}
            onMouseLeave={() => setHovered(null)}
            onClick={() => handleClick(action.id)}
            aria-label={action.label}
          >
            <span className="wheel-slice-icon">{action.icon}</span>
            <span className="wheel-slice-label">{action.label}</span>
            {isHovered && <span className="wheel-slice-hint">{action.hint}</span>}
          </button>
        );
      })}
    </div>
  );
}
