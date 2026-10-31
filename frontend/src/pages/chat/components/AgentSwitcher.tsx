import ViewportPopover from "@/components/ui/ViewportPopover";
import { useEffect, useId, useRef, useState } from "react";
import { Bot, Check, ChevronDown, Code2, Globe, ChartColumn } from "lucide-react";

import type { Agent } from "@/lib/api";

interface AgentSwitcherProps {
  agents: Agent[];
  selected: string;
  onSelect: (slug: string) => void;
}

export default function AgentSwitcher({ agents, selected, onSelect }: AgentSwitcherProps) {
  const [open, setOpen] = useState(false);
  const [highlighted, setHighlighted] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const listId = useId();

  useEffect(() => {
    if (open) listRef.current?.querySelectorAll<HTMLElement>('[role="option"]')[highlighted]?.focus();
  }, [open, highlighted]);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node) && !listRef.current?.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  useEffect(() => {
    if (open) {
      const idx = agents.findIndex((a) => a.slug === selected);
      setHighlighted(idx >= 0 ? idx : 0);
    }
  }, [open, agents, selected]);

  function closeAndRefocus() {
    setOpen(false);
    triggerRef.current?.focus();
  }

  function pick(slug: string) {
    onSelect(slug);
    closeAndRefocus();
  }

  function handleTriggerKeyDown(e: React.KeyboardEvent) {
    if (agents.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!open) setOpen(true);
      else setHighlighted((h) => (h + 1) % agents.length);
      return;
    }
    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) setOpen(true);
      else setHighlighted((h) => (h - 1 + agents.length) % agents.length);
      return;
    }
    if ((e.key === "Enter" || e.key === " ") && open) {
      e.preventDefault();
      const picked = agents[highlighted];
      if (picked) pick(picked.slug);
      return;
    }
    if (e.key === "Escape" && open) {
      e.preventDefault();
      closeAndRefocus();
    }
    if (open && (e.key === "Home" || e.key === "End")) {
      e.preventDefault(); setHighlighted(e.key === "Home" ? 0 : agents.length - 1);
    }
    if (open && e.key === "Tab") { setOpen(false); triggerRef.current?.focus(); }
  }

  const current = agents.find((a) => a.slug === selected);
  const AgentIcon = current?.agent_type === "coding" ? Code2 : current?.agent_type === "deep_research" ? Globe : current?.agent_type === "data_analysis" ? ChartColumn : Bot;

  return (
    <div ref={ref} className="relative min-w-0 max-w-full">
      <button
        ref={triggerRef}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={handleTriggerKeyDown}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        className="flex min-h-10 max-w-full items-center gap-2 rounded-lg border border-line bg-soft px-2 py-1.5 text-[12.5px] font-medium transition hover:border-brand/30 hover:bg-hover"
      >
        <AgentIcon aria-hidden="true" className="h-4 w-4 shrink-0 text-brand" />
        <span className="max-w-[96px] truncate sm:max-w-[200px]">{current?.name ?? selected}</span>
        <ChevronDown className={`h-3.5 w-3.5 text-tertiary transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <ViewportPopover ref={listRef} id={listId} anchorRef={triggerRef} width={320} align="start"
          onClose={() => setOpen(false)} onKeyDown={handleTriggerKeyDown}
          role="listbox"
          aria-label={current?.name ?? selected}
          className="rounded-2xl border border-line/80 bg-popover shadow-2xl"
        >
          <div className="max-h-80 overflow-y-auto py-1">
            {agents.map((a, i) => (
              <button
                key={a.slug}
                role="option"
                aria-selected={a.slug === selected}
                tabIndex={i === highlighted ? 0 : -1}
                onClick={() => pick(a.slug)}
                onMouseEnter={() => setHighlighted(i)}
                className={`flex w-full items-start gap-2.5 px-3 py-2.5 text-left transition ${
                  a.slug === selected ? "bg-brand/10" : i === highlighted ? "bg-hover" : "hover:bg-hover"
                }`}
              >
                <div className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${
                  a.slug === selected ? "bg-brand/15" : "bg-hover"
                }`}>
                  <Bot className={`h-3.5 w-3.5 ${a.slug === selected ? "text-brand" : "text-secondary"}`} />
                </div>
                <div className="min-w-0 flex-1">
                  <p className={`text-sm font-medium ${a.slug === selected ? "text-brand" : "text-primary"}`}>
                    {a.name}
                    <span className="ml-1.5 text-xs text-tertiary">@{a.slug}</span>
                  </p>
                  <p className="truncate text-xs text-tertiary">{a.description}</p>
                </div>
                {a.slug === selected && (
                  <Check className="mt-1 h-4 w-4 shrink-0 text-brand" />
                )}
              </button>
            ))}
          </div>
        </ViewportPopover>
      )}
    </div>
  );
}
