import { request } from "@/lib/api-client";

export interface Skill {
  id: string;
  name: string;
  description: string;
  content: string;
  scope: "shared" | "agent";
  agent_slug: string | null;
  is_enabled: boolean;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface SkillCreate {
  name: string;
  description: string;
  content?: string;
  scope?: "shared" | "agent";
  agent_slug?: string | null;
  is_enabled?: boolean;
}

export interface SkillUpdate {
  name?: string;
  description?: string;
  content?: string;
  is_enabled?: boolean;
}

export const skillsApi = {
  // Skills - shared library
  listAllSkills: () => request<Skill[]>("/admin/skills"),
  createSkill: (body: SkillCreate) =>
    request<Skill>("/admin/skills", { method: "POST", body: JSON.stringify(body) }),
  updateSkill: (id: string, body: SkillUpdate) =>
    request<Skill>(`/admin/skills/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteSkill: (id: string) =>
    request<void>(`/admin/skills/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
