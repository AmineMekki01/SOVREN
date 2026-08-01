import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { mergeAgentDraft } from "@/pages/admin/agents/agentUtils";

export interface DraftAgentPreview {
  tools: string[];
  suggested_prompts: string[];
}

export function useDraftAgentPreview(
  testDraft: boolean,
  selectedAgent: string,
  canPreviewDraft: boolean,
): DraftAgentPreview | null {
  const [preview, setPreview] = useState<DraftAgentPreview | null>(null);

  useEffect(() => {
    if (!testDraft || !selectedAgent || !canPreviewDraft) {
      setPreview(null);
      return;
    }
    let cancelled = false;
    api.getAgentSetting(selectedAgent)
      .then((raw) => {
        if (cancelled) return;
        const merged = mergeAgentDraft(raw);
        setPreview({
          tools: merged.tools ?? [],
          suggested_prompts: merged.suggested_prompts ?? [],
        });
      })
      .catch(() => {
        if (!cancelled) setPreview(null);
      });
    return () => {
      cancelled = true;
    };
  }, [testDraft, selectedAgent, canPreviewDraft]);

  return preview;
}
