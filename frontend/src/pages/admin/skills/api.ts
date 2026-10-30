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
  revision?: number;
  assigned_revision?: number|null;
  resources?: Record<string,string>;
  source?:string|null;
}

export interface BundleInput {files:Record<string,string>;source?:string|null;expected_revision?:number}
export interface BundlePreview {name:string;description:string;content:string;resources:Record<string,string>;source:string|null;digest:string;files:Record<string,string>}
export interface SkillRevision {revision:number;name:string;description:string;content:string;resources:Record<string,string>;source:string|null;digest:string}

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
  previewSkillBundle:(body:BundleInput)=>request<BundlePreview>('/admin/skill-bundles/preview',{method:'POST',body:JSON.stringify(body)}),
  previewSkillArchive:(file:File)=>{const body=new FormData();body.append('file',file);return request<BundlePreview>('/admin/skill-bundles/archive-preview',{method:'POST',body});},
  importSkillBundle:(body:BundleInput)=>request<Skill>('/admin/skill-bundles',{method:'POST',body:JSON.stringify(body)}),
  replaceSkillBundle:(id:string,body:BundleInput)=>request<Skill>(`/admin/skills/${encodeURIComponent(id)}/bundle`,{method:'POST',body:JSON.stringify(body)}),
  skillRevisions:(id:string)=>request<SkillRevision[]>(`/admin/skills/${encodeURIComponent(id)}/revisions`),
  rollbackSkill:(id:string,revision:number)=>request<Skill>(`/admin/skills/${encodeURIComponent(id)}/rollback`,{method:'POST',body:JSON.stringify({revision})}),
  pinSkillRevision:(slug:string,id:string,revision:number)=>request(`/admin/agents/${encodeURIComponent(slug)}/skills/${encodeURIComponent(id)}/revision`,{method:'PUT',body:JSON.stringify({revision})}),
  // Skills - shared library
  listAllSkills: () => request<Skill[]>("/admin/skills"),
  createSkill: (body: SkillCreate) =>
    request<Skill>("/admin/skills", { method: "POST", body: JSON.stringify(body) }),
  updateSkill: (id: string, body: SkillUpdate) =>
    request<Skill>(`/admin/skills/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteSkill: (id: string) =>
    request<void>(`/admin/skills/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
