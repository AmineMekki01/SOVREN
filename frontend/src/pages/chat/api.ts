import { request } from "@/lib/api-client";
import type { MessageFeedback, WorkflowStepTrace } from "@/pages/admin/agents/api";

export interface WorkflowRunTrace {
  workflow_slug: string;
  workflow_name: string;
  output: string;
  steps: WorkflowStepTrace[];
}

export interface Conversation {
  id: string;
  title: string | null;
  folder_id: string | null;
  entry_agent: string | null;
  shared_from_conversation_id?: string | null;
  shared_by_user_id?: string | null;
  shared_at?: string | null;
  shared_base_message_count?: number | null;
  created_at: string;
  updated_at: string;
}

export interface ShareableUser {
  id: string;
  email: string;
  first_name: string | null;
  last_name: string | null;
}

export interface ConversationShare {
  forked_conversation_id: string;
  original_conversation_id: string;
  recipient_user_id: string;
  recipient_email: string;
  recipient_name: string | null;
  title: string | null;
  shared_at: string;
}

export interface ConversationFolder {
  id: string;
  name: string;
  color: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationFolderCreate {
  name: string;
  color?: string | null;
}

export interface ConversationFolderUpdate {
  name?: string;
  color?: string | null;
}

export interface ChatAttachment {
  id: string;
  filename: string;
  mime_type: string | null;
  file_size: number;
  extracted_text: string | null;
  extraction_status?: string | null;
  created_at: string;
}

export interface PendingQuestion {
  node_id: string;
  question: string;
  answer_type: "text" | "options";
  options: string[] | null;
  answer: string | null;
  answered_at: string | null;
}

export interface NewPendingQuestionPayload {
  message_id: string;
  created_at: string;
  agent_id: string | null;
  pending_question: PendingQuestion;
}

export interface ClauseCitation {
  source: "guidelines" | "template";
  locator: string;
}

export interface ClauseFinding {
  clause_id: string;
  clause_title: string;
  contract_text_excerpt: string;
  verdict: "critical" | "moderate" | "compliant";
  issue_explanation: string;
  citations: ClauseCitation[];
  suggested_text: string | null;
}

export interface ContractReview {
  critical_count: number;
  moderate_count: number;
  compliant_count: number;
  findings: ClauseFinding[];
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  agent_id: string | null;
  agent_type?: string | null;
  citations: unknown[] | null;
  chart_data?: Record<string, unknown> | null;
  workflow_runs?: WorkflowRunTrace[] | null;
  pending_question?: PendingQuestion | null;
  contract_review?: ContractReview | null;
  has_trace: boolean;
  status?: "success" | "error";
  error_category?: string | null;
  attachments: ChatAttachment[];
  created_at: string;
}

export interface MessageCostCall {
  id: string;
  operation: string;
  provider: string;
  model: string;
  model_name: string;
  input_tokens: number;
  output_tokens: number;
  resource_units: number;
  resource_unit: string;
  billing_class: string;
  cost_status: string;
  billed_cost_eur: number | null;
  billed_credits: number | null;
  created_at: string;
}

export interface MessageCostDetails {
  message_id: string;
  conversation_id: string;
  has_usage_records: boolean;
  billed_cost_eur: number;
  billed_credits: number;
  unpriced_operation_count: number;
  calls: MessageCostCall[];
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
  shared_by_name?: string | null;
}

export interface AgentMemoryOut {
  id: string;
  category: string;
  content: string;
  status: string;
  importance_score: number;
  tags: string[] | null;
  access_count: number;
  created_at: string;
  updated_at: string;
}

export interface JiraTicketDraft {
  summary: string;
  description: string;
  project_key: string | null;
  issue_type: string;
}

export interface JiraTicket {
  id: string;
  key: string;
  url: string;
  summary: string;
}

export interface MessageFeedbackCreate {
  thumbs_up: boolean;
  comment?: string | null;
  screenshot_attachment_id?: string | null;
}

export const chatApi = {
  getWsTicket: () => request<{ ticket: string }>("/auth/ws-ticket", { method: "POST" }),
  listConversations: (folderId?: string | null, unfiled?: boolean) => {
    const params = new URLSearchParams();
    if (unfiled) params.set("unfiled", "true");
    else if (folderId !== undefined && folderId !== null) params.set("folder_id", folderId);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<Conversation[]>(`/conversations${qs}`);
  },
  searchConversations: (q: string, agentSlug?: string) => {
    const params = [
      q ? `q=${encodeURIComponent(q)}` : "",
      agentSlug ? `agent_slug=${encodeURIComponent(agentSlug)}` : "",
    ].filter(Boolean);
    return request<Conversation[]>(`/conversations/search?${params.join("&")}`);
  },
  createConversation: () => request<Conversation>("/conversations", { method: "POST" }),
  getConversation: (id: string) => request<ConversationDetail>(`/conversations/${id}`),
  getMessageCost: (conversationId: string, messageId: string) =>
    request<MessageCostDetails>(`/chat/${conversationId}/messages/${messageId}/cost`),
  deleteConversation: (id: string) =>
    request<void>(`/conversations/${id}`, { method: "DELETE" }),
  moveConversationToFolder: (id: string, folderId: string | null) =>
    request<Conversation>(`/conversations/${id}/folder`, {
      method: "PATCH",
      body: JSON.stringify({ folder_id: folderId }),
    }),
  renameConversation: (id: string, title: string) =>
    request<Conversation>(`/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),

  // Conversation sharing (fork a copy into a teammate's account)
  listShareableUsers: () => request<ShareableUser[]>("/conversations/shareable-users"),
  shareConversation: (id: string, recipientUserIds: string[]) =>
    request<ConversationShare[]>(`/conversations/${id}/share`, {
      method: "POST",
      body: JSON.stringify({ recipient_user_ids: recipientUserIds }),
    }),
  listSharedWithMe: () => request<Conversation[]>("/conversations/shared-with-me"),
  listSharedByMe: () => request<ConversationShare[]>("/conversations/shared-by-me"),

  // Conversation folders
  listConversationFolders: () => request<ConversationFolder[]>("/conversation-folders"),
  createConversationFolder: (body: ConversationFolderCreate) =>
    request<ConversationFolder>("/conversation-folders", { method: "POST", body: JSON.stringify(body) }),
  updateConversationFolder: (id: string, body: ConversationFolderUpdate) =>
    request<ConversationFolder>(`/conversation-folders/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteConversationFolder: (id: string) =>
    request<void>(`/conversation-folders/${id}`, { method: "DELETE" }),

  getAgentMemories: (slug: string) => request<AgentMemoryOut[]>(`/agents/${encodeURIComponent(slug)}/memory`),
  deleteAgentMemory: (slug: string, memoryId: string) =>
    request<void>(`/agents/${encodeURIComponent(slug)}/memory/${memoryId}`, { method: "DELETE" }),

  // Jira
  generateJiraDraft: (conversationId: string) =>
    request<JiraTicketDraft>(`/chat/${conversationId}/actions/jira-draft`, { method: "POST" }),
  createJiraTicket: (conversationId: string, body: Omit<JiraTicketDraft, "project_key"> & { project_key?: string | null }) =>
    request<JiraTicket>(`/chat/${conversationId}/actions/jira-create`, { method: "POST", body: JSON.stringify(body) }),

  // Chat file upload
  uploadChatFile: (conversationId: string, file: File, subfolder?: string) => {
    const formData = new FormData();
    formData.append("file", file);
    const qs = subfolder ? `?subfolder=${encodeURIComponent(subfolder)}` : "";
    return request<ChatAttachment>(`/chat/${conversationId}/upload${qs}`, {
      method: "POST",
      body: formData,
    });
  },

  // Message feedback
  submitMessageFeedback: (conversationId: string, messageId: string, body: MessageFeedbackCreate) =>
    request<MessageFeedback>(`/chat/${conversationId}/messages/${messageId}/feedback`, { method: "POST", body: JSON.stringify(body) }),
  uploadFeedbackScreenshot: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return request<ChatAttachment>("/feedback/upload-screenshot", {
      method: "POST",
      body: formData,
    });
  },
};
