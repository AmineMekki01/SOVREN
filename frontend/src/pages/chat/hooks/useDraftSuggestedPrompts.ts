import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { mergeAgentDraft } from "@/pages/admin/agents/agentUtils";

// Test Draft previews the agent's unpublished draft_config server-side for
// the actual LLM response, but GET /agents (ChatPage's `agents` state) only
// ever returns live column values. Client-rendered UI driven by that
// list (like suggestion chips) would otherwise never reflect a draft until
// Publish. Fetch and merge the draft here, scoped to the one selected
// agent, only while Test Draft is on.
export function useDraftSuggestedPrompts(
  testDraft: boolean,
  selectedAgent: string,
  canPreviewDraft: boolean,
): string[] | null {
  const [draftSuggestedPrompts, setDraftSuggestedPrompts] = useState<string[] | null>(null);

  useEffect(() => {
    if (!testDraft || !selectedAgent || !canPreviewDraft) {
      setDraftSuggestedPrompts(null);
      return;
    }
    let cancelled = false;
    api.getAgentSetting(selectedAgent)
      .then((raw) => {
        if (cancelled) return;
        setDraftSuggestedPrompts(mergeAgentDraft(raw).suggested_prompts ?? []);
      })
      .catch(() => {
        if (!cancelled) setDraftSuggestedPrompts(null);
      });
    return () => {
      cancelled = true;
    };
  }, [testDraft, selectedAgent, canPreviewDraft]);

  return draftSuggestedPrompts;
}
