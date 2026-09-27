import { describe, expect, it, vi } from "vitest";
import { chatApi } from "./api";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({
  request: vi.fn(),
}));

describe("chatApi", () => {
  it("listConversations GETs /conversations with no query string by default", () => {
    chatApi.listConversations();

    expect(request).toHaveBeenCalledWith("/conversations");
  });

  it("listConversations appends folder_id when given", () => {
    chatApi.listConversations("folder-1");

    expect(request).toHaveBeenCalledWith("/conversations?folder_id=folder-1");
  });

  it("listConversations appends unfiled=true and ignores folderId when unfiled is true", () => {
    chatApi.listConversations("folder-1", true);

    expect(request).toHaveBeenCalledWith("/conversations?unfiled=true");
  });

  it("searchConversations GETs the search endpoint with an encoded query", () => {
    chatApi.searchConversations("hello world");

    expect(request).toHaveBeenCalledWith("/conversations/search?q=hello%20world");
  });

  it("searchConversations includes the optional agent filter", () => {
    chatApi.searchConversations("policy", "hr-specialist");

    expect(request).toHaveBeenCalledWith("/conversations/search?q=policy&agent_slug=hr-specialist");
  });

  it("createConversation POSTs /conversations", () => {
    chatApi.createConversation();

    expect(request).toHaveBeenCalledWith("/conversations", { method: "POST" });
  });

  it("getConversation GETs the conversation by id", () => {
    chatApi.getConversation("conv-1");

    expect(request).toHaveBeenCalledWith("/conversations/conv-1");
  });

  it("getMessageCost GETs cost details for an owned assistant message", () => {
    chatApi.getMessageCost("conv-1", "msg-1");

    expect(request).toHaveBeenCalledWith("/chat/conv-1/messages/msg-1/cost");
  });

  it("deleteConversation DELETEs the conversation by id", () => {
    chatApi.deleteConversation("conv-1");

    expect(request).toHaveBeenCalledWith("/conversations/conv-1", { method: "DELETE" });
  });

  it("moveConversationToFolder PATCHes folder_id", () => {
    chatApi.moveConversationToFolder("conv-1", "folder-2");

    expect(request).toHaveBeenCalledWith("/conversations/conv-1/folder", {
      method: "PATCH",
      body: JSON.stringify({ folder_id: "folder-2" }),
    });
  });

  it("renameConversation PATCHes title", () => {
    chatApi.renameConversation("conv-1", "New title");

    expect(request).toHaveBeenCalledWith("/conversations/conv-1", {
      method: "PATCH",
      body: JSON.stringify({ title: "New title" }),
    });
  });

  it("listConversationFolders GETs /conversation-folders", () => {
    chatApi.listConversationFolders();

    expect(request).toHaveBeenCalledWith("/conversation-folders");
  });

  it("createConversationFolder POSTs the folder body", () => {
    chatApi.createConversationFolder({ name: "Work", color: "#3b82f6" });

    expect(request).toHaveBeenCalledWith("/conversation-folders", {
      method: "POST",
      body: JSON.stringify({ name: "Work", color: "#3b82f6" }),
    });
  });

  it("updateConversationFolder PUTs the folder body", () => {
    chatApi.updateConversationFolder("folder-1", { name: "Renamed" });

    expect(request).toHaveBeenCalledWith("/conversation-folders/folder-1", {
      method: "PUT",
      body: JSON.stringify({ name: "Renamed" }),
    });
  });

  it("deleteConversationFolder DELETEs the folder by id", () => {
    chatApi.deleteConversationFolder("folder-1");

    expect(request).toHaveBeenCalledWith("/conversation-folders/folder-1", { method: "DELETE" });
  });

  it("getAgentMemories GETs the agent's memory endpoint, encoding the slug", () => {
    chatApi.getAgentMemories("hr agent");

    expect(request).toHaveBeenCalledWith("/agents/hr%20agent/memory");
  });

  it("deleteAgentMemory DELETEs a specific memory", () => {
    chatApi.deleteAgentMemory("hr", "mem-1");

    expect(request).toHaveBeenCalledWith("/agents/hr/memory/mem-1", { method: "DELETE" });
  });

  it("generateJiraDraft POSTs the draft-generation endpoint", () => {
    chatApi.generateJiraDraft("conv-1");

    expect(request).toHaveBeenCalledWith("/chat/conv-1/actions/jira-draft", { method: "POST" });
  });

  it("createJiraTicket POSTs the ticket body", () => {
    const body = { summary: "Bug", description: "Details", issue_type: "Bug" };
    chatApi.createJiraTicket("conv-1", body);

    expect(request).toHaveBeenCalledWith("/chat/conv-1/actions/jira-create", {
      method: "POST",
      body: JSON.stringify(body),
    });
  });

  it("uploadChatFile POSTs a FormData body containing the file", () => {
    const file = new File(["hello"], "hello.txt", { type: "text/plain" });
    chatApi.uploadChatFile("conv-1", file);

    const [path, options] = vi.mocked(request).mock.calls.at(-1)!;
    expect(path).toBe("/chat/conv-1/upload");
    expect(options?.method).toBe("POST");
    expect(options?.body).toBeInstanceOf(FormData);
    expect((options!.body as FormData).get("file")).toBe(file);
  });

  it("uploadChatFile appends a subfolder query param when given", () => {
    const file = new File(["hello"], "hello.txt", { type: "text/plain" });
    chatApi.uploadChatFile("conv-1", file, "receipts");

    const [path] = vi.mocked(request).mock.calls.at(-1)!;
    expect(path).toBe("/chat/conv-1/upload?subfolder=receipts");
  });

  it("submitMessageFeedback POSTs the feedback body", () => {
    chatApi.submitMessageFeedback("conv-1", "msg-1", { thumbs_up: true, comment: "great" });

    expect(request).toHaveBeenCalledWith("/chat/conv-1/messages/msg-1/feedback", {
      method: "POST",
      body: JSON.stringify({ thumbs_up: true, comment: "great" }),
    });
  });

  it("uploadFeedbackScreenshot POSTs a FormData body containing the file", () => {
    const file = new File(["img"], "screenshot.png", { type: "image/png" });
    chatApi.uploadFeedbackScreenshot(file);

    const [path, options] = vi.mocked(request).mock.calls.at(-1)!;
    expect(path).toBe("/feedback/upload-screenshot");
    expect((options!.body as FormData).get("file")).toBe(file);
  });
});
