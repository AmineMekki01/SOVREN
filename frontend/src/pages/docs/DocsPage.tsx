import { useMemo, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ArrowLeft, BookOpen, Search } from "lucide-react";
import AccountMenu from "@/components/AccountMenu";
import Input from "@/components/ui/Input";
import ResponsiveNavigation, { NavigationTrigger, useNavigationDrawer } from "@/components/ui/ResponsiveNavigation";
import { useWorkspaceViewport } from "@/hooks/useWorkspaceViewport";
import { useAuth } from "@/stores/auth";
import { type DocArticle, type DocLocale, type DocSection, docsForSection } from "./docsContent";

// Mirrors the real access rules in AdminLayout's visibleNavGroups: admins see every
// admin page, ai_admins lose the whole "Team" group (Users + SSO), and analysts/plain
// users have no access to any admin page this guide currently covers.
const AI_ADMIN_HIDDEN_SLUGS = new Set(["users-and-sso"]);

function visibleAdminDocs(role: string | undefined, locale: DocLocale): DocArticle[] {
  const adminDocs = docsForSection("admin", locale);
  if (role === "admin") return adminDocs;
  if (role === "ai_admin") return adminDocs.filter((d) => !AI_ADMIN_HIDDEN_SLUGS.has(d.slug));
  return [];
}

function DocLink({ href, children }: { href?: string; children?: React.ReactNode }) {
  if (href?.startsWith("/")) {
    return (
      <Link to={href} className="text-brand-hover underline">
        {children}
      </Link>
    );
  }
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}

function DocImage({ src, alt }: { src?: string; alt?: string }) {
  return (
    <figure className="my-4">
      <img src={src} alt={alt} className="w-full rounded-lg border border-line shadow-sm" loading="lazy" />
      {alt && <figcaption className="mt-1.5 text-center text-xs text-tertiary">{alt}</figcaption>}
    </figure>
  );
}

// A markdown paragraph whose only content is an image (our screenshots) would otherwise
// render as <p><figure>...</figure></p>, which is invalid HTML (figure/figcaption can't
// nest inside p) and trips a React hydration warning. Unwrap the <p> in that one case.
function DocParagraph({ node, children }: { node?: { children?: Array<{ type: string; tagName?: string }> }; children?: React.ReactNode }) {
  const only = node?.children?.length === 1 ? node.children[0] : undefined;
  const isImageOnly = only?.type === "element" && only.tagName === "img";
  if (isImageOnly) return <>{children}</>;
  return <p>{children}</p>;
}

// Groups articles by their `group` i18n key, preserving manifest order, so each
// guide's sidebar mirrors the real app's own nav grouping (see docsContent.ts).
function groupBy(articles: DocArticle[]): { group: string; items: DocArticle[] }[] {
  const groups: { group: string; items: DocArticle[] }[] = [];
  for (const a of articles) {
    let g = groups.find((g) => g.group === a.group);
    if (!g) {
      g = { group: a.group, items: [] };
      groups.push(g);
    }
    g.items.push(a);
  }
  return groups;
}

function SectionGroup({
  title,
  articles,
  activeSection,
  activeSlug,
  query,
  divider = false,
}: {
  title: string;
  articles: DocArticle[];
  activeSection: DocSection;
  activeSlug: string;
  query: string;
  divider?: boolean;
}) {
  const { t } = useTranslation();
  const filtered = articles.filter(
    (d) =>
      !query ||
      d.title.toLowerCase().includes(query) ||
      d.description.toLowerCase().includes(query)
  );
  if (filtered.length === 0) return null;

  return (
    <div className={divider ? "border-t border-line pt-5" : undefined}>
      <p className="px-2 pb-2.5 text-[13px] font-semibold text-primary">{title}</p>
      <div className="space-y-4">
        {groupBy(filtered).map(({ group, items }) => (
          <div key={group}>
            <p className="eyebrow px-2 pb-1">{t(group)}</p>
            <div className="space-y-0.5">
              {items.map((a) => (
                <Link
                  key={a.slug}
                  to={`/docs/${a.section}/${a.slug}`}
                  className={`block rounded-lg px-2.5 py-1.5 text-sm transition ${
                    a.section === activeSection && a.slug === activeSlug
                      ? "bg-brand/10 font-medium text-brand"
                      : "text-secondary hover:bg-hover hover:text-primary"
                  }`}
                >
                  {a.title}
                </Link>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function DocsPage() {
  const { t, i18n } = useTranslation();
  const { user, isAdmin, isAIAdmin, isAnalyst } = useAuth();
  const { section, slug } = useParams<{ section: string; slug: string }>();
  const [query, setQuery] = useState("");
  const navigation = useNavigationDrawer(`${section}/${slug}`);
  const viewportRef = useWorkspaceViewport();

  const locale: DocLocale = i18n.language?.startsWith("fr") ? "fr" : "en";
  const canSeeAdminConsole = isAdmin() || isAIAdmin() || isAnalyst();
  const adminDocs = useMemo(() => visibleAdminDocs(user?.role, locale), [user?.role, locale]);
  const userDocs = useMemo(() => docsForSection("user", locale), [locale]);
  const allowedDocs = useMemo(() => [...adminDocs, ...userDocs], [adminDocs, userDocs]);

  const activeSection: DocSection = section === "user" ? "user" : "admin";
  const doc =
    (slug && allowedDocs.find((d) => d.section === activeSection && d.slug === slug)) || allowedDocs[0];

  const noMatches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return false;
    return !allowedDocs.some((d) => d.title.toLowerCase().includes(q) || d.description.toLowerCase().includes(q));
  }, [query, allowedDocs]);

  if (!doc) return <Navigate to="/" replace />;

  return (
    <div ref={viewportRef} className="workspace-viewport flex min-w-0 overflow-hidden bg-canvas">
      <ResponsiveNavigation id="docs-navigation" label={t("docs.title")} desktop={navigation.desktop}
        open={navigation.open} onClose={() => navigation.setOpen(false)} className="lg:w-72">
      <div className="min-h-0 overflow-y-auto p-4">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 text-sm">
          <div className="flex min-w-0 flex-wrap items-center gap-3">
            {canSeeAdminConsole && (
              <>
                <Link to="/admin" className="flex items-center gap-1.5 text-secondary hover:text-primary">
                  <ArrowLeft className="h-3.5 w-3.5" />
                  {t("docs.backToAdmin")}
                </Link>
                <span className="text-tertiary">·</span>
              </>
            )}
            <Link to="/" className="flex items-center gap-1.5 text-secondary hover:text-primary">
              {!canSeeAdminConsole && <ArrowLeft className="h-3.5 w-3.5" />}
              {t("docs.backToChat")}
            </Link>
          </div>
          <AccountMenu compact />
        </div>
        <div className="mb-4 flex items-center gap-2 text-primary">
          <BookOpen className="h-4 w-4 text-tertiary" />
          <h1 className="text-sm font-semibold">{t("docs.title")}</h1>
        </div>
        <div className="relative mb-4">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-tertiary" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value.toLowerCase())}
            placeholder={t("docs.searchPlaceholder")}
            className="pl-8"
          />
        </div>
        <nav className="space-y-5">
          <SectionGroup title={t("docs.adminGuide")} articles={adminDocs} activeSection={doc.section} activeSlug={doc.slug} query={query} />
          <SectionGroup title={t("docs.userGuide")} articles={userDocs} activeSection={doc.section} activeSlug={doc.slug} query={query} divider={adminDocs.length > 0} />
          {noMatches && <p className="px-2 text-xs text-tertiary">{t("docs.noResults")}</p>}
        </nav>
      </div>
      </ResponsiveNavigation>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="flex shrink-0 items-center gap-2 border-b border-line bg-card px-2 pt-[env(safe-area-inset-top)] lg:hidden">
          <NavigationTrigger id="docs-navigation" open={navigation.open} onClick={() => navigation.setOpen(true)} />
          <span className="min-w-0 truncate text-sm font-semibold">{t("docs.title")}</span>
        </header>
      <main className="min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto">
      <article className="mx-auto min-w-0 max-w-3xl px-4 py-6 sm:px-8 sm:py-8">
        <div className="prose-chat text-sm leading-relaxed text-primary">
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ a: DocLink, img: DocImage, p: DocParagraph }}>
            {doc.content}
          </ReactMarkdown>
        </div>
      </article>
      </main>
      </div>
    </div>
  );
}
