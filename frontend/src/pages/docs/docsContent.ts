export type DocSection = "admin" | "user";
export type DocLocale = "en" | "fr";

export interface DocArticle {
  slug: string;
  section: DocSection;
  title: string;
  description: string;
  /** i18n key for the sidebar subheading this article renders under, mirroring the app's real nav grouping. */
  group: string;
  content: string;
}

interface DocMeta {
  slug: string;
  section: DocSection;
  group: string;
  title: Record<DocLocale, string>;
  description: Record<DocLocale, string>;
}

// Order here is the order articles appear in the sidebar within each section.
// `group` mirrors AdminLayout's navGroups (adminNav.groupTeam/groupAgentStudio/groupIntegrations/groupMonitoring)
// for admin docs, so the guide's structure matches the real admin sidebar the reader is looking at.
const MANIFEST: DocMeta[] = [
  { slug: "getting-started", section: "admin", group: "docs.groupGettingStarted",
    title: { en: "Getting started", fr: "Prise en main" },
    description: { en: "The recommended setup order for a new tenant.", fr: "L'ordre de configuration recommandé pour un nouveau tenant." } },
  { slug: "users-and-sso", section: "admin", group: "adminNav.groupTeam",
    title: { en: "Users & Single Sign-On", fr: "Utilisateurs et authentification unique" },
    description: { en: "Invite your team and configure SSO.", fr: "Invitez votre équipe et configurez le SSO." } },
  { slug: "manage-agents", section: "admin", group: "adminNav.groupAgentStudio",
    title: { en: "Agents", fr: "Agents" },
    description: { en: "Create, configure, and publish an agent.", fr: "Créez, configurez et publiez un agent." } },
  { slug: "agent-templates", section: "admin", group: "adminNav.groupAgentStudio",
    title: { en: "Agent Templates", fr: "Modèles d'agents" },
    description: { en: "Deploy a ready-made agent instead of building one from scratch.", fr: "Déployez un agent prêt à l'emploi au lieu d'en construire un de zéro." } },
  { slug: "skills", section: "admin", group: "adminNav.groupAgentStudio",
    title: { en: "Skills", fr: "Compétences" },
    description: { en: "Maintain the shared library of written procedures agents can follow.", fr: "Gérez la bibliothèque partagée de procédures écrites que les agents peuvent suivre." } },
  { slug: "tools", section: "admin", group: "adminNav.groupAgentStudio",
    title: { en: "Tools", fr: "Outils" },
    description: { en: "Register actions agents can take.", fr: "Déclarez les actions que les agents peuvent effectuer." } },
  { slug: "workflows", section: "admin", group: "adminNav.groupAgentStudio",
    title: { en: "Workflows", fr: "Workflows" },
    description: { en: "Build a fixed multi-step procedure visually.", fr: "Construisez visuellement une procédure fixe en plusieurs étapes." } },
  { slug: "llm-models", section: "admin", group: "adminNav.groupAgentStudio",
    title: { en: "LLM Models", fr: "Modèles LLM" },
    description: { en: "Tenant-wide model policy and tracing.", fr: "Politique de modèles et traçage à l'échelle du tenant." } },
  { slug: "secrets", section: "admin", group: "adminNav.groupIntegrations",
    title: { en: "Secrets", fr: "Secrets" },
    description: { en: "Store credentials for external systems.", fr: "Stockez les identifiants des systèmes externes." } },
  { slug: "api-keys", section: "admin", group: "adminNav.groupIntegrations",
    title: { en: "Agent API Keys", fr: "Clés API d'agents" },
    description: { en: "Expose a published agent to external systems via REST or MCP.", fr: "Exposez un agent publié à des systèmes externes via REST ou MCP." } },
  { slug: "connectors", section: "admin", group: "adminNav.groupIntegrations",
    title: { en: "Connectors", fr: "Connecteurs" },
    description: { en: "Turn a secret into a named, reusable connection.", fr: "Transformez un secret en une connexion nommée et réutilisable." } },
  { slug: "knowledge-sources", section: "admin", group: "adminNav.groupIntegrations",
    title: { en: "Knowledge Sources", fr: "Sources de connaissances" },
    description: { en: "Sync content so agents can retrieve from it.", fr: "Synchronisez du contenu pour que les agents puissent y puiser." } },
  { slug: "upload-settings", section: "admin", group: "adminNav.groupIntegrations",
    title: { en: "Upload Settings", fr: "Paramètres de téléversement" },
    description: { en: "Let end-users attach files in chat.", fr: "Autorisez les utilisateurs à joindre des fichiers dans le chat." } },
  { slug: "usage", section: "admin", group: "adminNav.groupMonitoring",
    title: { en: "Usage", fr: "Utilisation" },
    description: { en: "Credit consumption, cost breakdown, and plan limits.", fr: "Consommation de crédits, répartition des coûts et limites du forfait." } },
  { slug: "analytics", section: "admin", group: "adminNav.groupMonitoring",
    title: { en: "Analytics", fr: "Analytique" },
    description: { en: "Adoption, feedback, error rate, and retention per agent.", fr: "Adoption, retours, taux d'erreur et rétention par agent." } },
  { slug: "notifications", section: "admin", group: "adminNav.groupMonitoring",
    title: { en: "Notifications", fr: "Notifications" },
    description: { en: "Send a tenant-wide announcement and review admin alerts.", fr: "Envoyez une annonce à tout le tenant et consultez les alertes admin." } },
  { slug: "system-status", section: "admin", group: "adminNav.groupMonitoring",
    title: { en: "System Status", fr: "État du système" },
    description: { en: "Live sync and connector health.", fr: "État en direct de la synchronisation et des connecteurs." } },
  { slug: "support", section: "admin", group: "adminNav.groupMonitoring",
    title: { en: "Support", fr: "Assistance" },
    description: { en: "Report a problem and browse known issues.", fr: "Signalez un problème et consultez les problèmes connus." } },
  { slug: "audit-log", section: "admin", group: "adminNav.groupMonitoring",
    title: { en: "Audit Log", fr: "Journal d'audit" },
    description: { en: "Who did what, and when.", fr: "Qui a fait quoi, et quand." } },
  { slug: "getting-started", section: "user", group: "docs.groupConversations",
    title: { en: "Starting a conversation", fr: "Démarrer une conversation" },
    description: { en: "Sending messages, reasoning depth, sources, folders.", fr: "Envoyer des messages, profondeur de raisonnement, sources, dossiers." } },
  { slug: "mentioning-agents", section: "user", group: "docs.groupAgents",
    title: { en: "Choosing and mentioning agents", fr: "Choisir et mentionner des agents" },
    description: { en: "Switch agents or mention one for a single exchange.", fr: "Changez d'agent ou mentionnez-en un pour un seul échange." } },
  { slug: "uploading-files", section: "user", group: "docs.groupFiles",
    title: { en: "Uploading files", fr: "Téléverser des fichiers" },
    description: { en: "Attach a document to your question.", fr: "Joignez un document à votre question." } },
  { slug: "notifications", section: "user", group: "docs.groupAccount",
    title: { en: "Notifications", fr: "Notifications" },
    description: { en: "See updates and announcements relevant to you.", fr: "Consultez les mises à jour et annonces qui vous concernent." } },
  { slug: "account-and-settings", section: "user", group: "docs.groupAccount",
    title: { en: "Account and settings", fr: "Compte et paramètres" },
    description: { en: "Theme, language, and your data.", fr: "Thème, langue et vos données." } },
];

const modules = import.meta.glob("./content/**/*.md", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

// French content lives alongside the English file as `<slug>.fr.md`. Falls back to the
// English file if a French translation is missing, so a new article never 404s in French.
function loadContent(section: DocSection, slug: string, locale: DocLocale): string {
  const enPath = `./content/${section}/${slug}.md`;
  if (locale === "fr") {
    const frPath = `./content/${section}/${slug}.fr.md`;
    if (modules[frPath]) return modules[frPath];
  }
  const content = modules[enPath];
  if (!content) throw new Error(`Missing doc content at ${enPath}`);
  return content;
}

export function docsForSection(section: DocSection, locale: DocLocale = "en"): DocArticle[] {
  return MANIFEST.filter((m) => m.section === section).map((m) => ({
    slug: m.slug,
    section: m.section,
    group: m.group,
    title: m.title[locale] ?? m.title.en,
    description: m.description[locale] ?? m.description.en,
    content: loadContent(m.section, m.slug, locale),
  }));
}

export function getDoc(section: DocSection, slug: string, locale: DocLocale = "en"): DocArticle | undefined {
  return docsForSection(section, locale).find((d) => d.slug === slug);
}
