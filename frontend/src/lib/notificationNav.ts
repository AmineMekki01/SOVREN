import type { Notification } from "@/lib/api";

/** Where clicking a notification should take the viewer, or null if it has
 * nowhere to go (an unrecognized type -- safer to do nothing than guess). */
export interface NotificationTarget {
  pathname: string;
  state?: Record<string, unknown>;
}

export function getNotificationTarget(n: Notification): NotificationTarget | null {
  switch (n.action) {
    case "conversation":
      return n.conversation_id ? { pathname: `/${n.conversation_id}` } : null;
    case "agent":
      return n.agent_slug ? { pathname: "/", state: { presetAgentSlug: n.agent_slug } } : null;
    case "usage":
      return { pathname: "/admin/usage" };
    case "agents":
      return { pathname: "/admin/agents" };
    case "platform_access_requests":
      return { pathname: "/platform/access-requests" };
    case "platform_issue_reports":
      return { pathname: "/platform/issue-reports" };
    default:
      return null;
  }
}
