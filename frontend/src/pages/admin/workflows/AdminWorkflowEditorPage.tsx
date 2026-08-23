import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Loader2 } from "lucide-react";

import { api, type AgentSetting } from "@/lib/api";
import AgentWorkflowEditor from "@/pages/admin/agents/AgentWorkflowEditor";

export default function AdminWorkflowEditorPage() {
  const { workflowSlug } = useParams<{ workflowSlug: string }>();
  const [agents, setAgents] = useState<AgentSetting[]>([]);

  useEffect(() => {
    api.listAgentSettings().then(setAgents).catch(() => setAgents([]));
  }, []);

  if (!workflowSlug) return null;
  if (agents.length === 0) return <div className="flex justify-center py-16 text-tertiary"><Loader2 className="h-5 w-5 animate-spin" /></div>;

  return <AgentWorkflowEditor agentSlug="__workspace__" workflowSlug={workflowSlug} agents={agents} />;
}
