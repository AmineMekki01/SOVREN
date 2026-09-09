import type { Notification } from "@/lib/api";

/** Where clicking a notification should take the viewer, or null if it has
 * nowhere to go (an unrecognized type -- safer to do nothing than guess). */
export interface NotificationTarget {
  pathname: string;
  state?: Record<string, unknown>;
}

export function getNotificationTarget(n: Notification): NotificationTarget | null {
  if (n.category === "user") {
    if (n.type === "conversation_shared" && n.conversation_id) {
      return { pathname: `/${n.conversation_id}` };
    }
    return n.agent_slug ? { pathname: "/", state: { presetAgentSlug: n.agent_slug } } : null;
  }
  switch (n.type) {
    case "credit_threshold":
    case "credit_exhausted":
      return { pathname: "/admin/usage" };
    case "sovereignty_drift":
      return { pathname: "/admin/agents" };
    default:
      return null;
  }
}
