import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { RefreshCw, AlertTriangle, Info } from "lucide-react";
import {
  api,
  type AgentLabel,
  type AdoptionPoint,
  type AdoptionSummaryPoint,
  type AgentModelBreakdown,
  type ErrorRatePoint,
  type FeedbackTrendPoint,
  type RetentionPoint,
} from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Select from "@/components/ui/Select";
import Tag from "@/components/ui/Tag";
import { cn } from "@/components/ui/cn";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";
import MultiSeriesChart, { type ChartSeries } from "./MultiSeriesChart";

const DAY_OPTIONS = [7, 14, 30, 90];

/** CSS-hover tooltip, not the native `title` attribute -- browsers gate
 * `title` behind a ~1s OS hover delay that can't be shortened, which read
 * as sluggish for a hint people check often. */
function HoverTip({ text, children, align = "center" }: { text: string; children: React.ReactNode; align?: "center" | "end" }) {
  return (
    <span className={cn("group relative inline-flex", align === "end" && "justify-end")}>
      {children}
      <span
        className={cn(
          "pointer-events-none absolute top-full z-50 mt-1.5 w-56 border border-line bg-card px-2.5 py-1.5 text-left text-xs font-normal normal-case leading-snug tracking-normal text-secondary opacity-0 shadow-lg transition-opacity duration-75 group-hover:opacity-100",
          align === "end" ? "right-0" : "left-1/2 -translate-x-1/2"
        )}
      >
        {text}
      </span>
    </span>
  );
}

function InfoHint({ text }: { text: string }) {
  return (
    <HoverTip text={text}>
      <Info className="h-3 w-3 shrink-0 cursor-help text-tertiary hover:text-secondary" />
    </HoverTip>
  );
}

type ScoreTier = "success" | "warning" | "danger";

export interface LeaderboardRow {
  slug: string;
  name: string;
  activeUsers: number | null;
  conversations: number | null;
  tenantUserCount: number;
  reachPct: number | null;
  upRatePct: number | null;
  errorRatePct: number | null;
  retentionPct: number | null;
  retentionCohortSize: number;
  adoptionScore: number | null;
  adoptionScoreBasis: "reach_and_retention" | "reach_only" | null;
  credits: number | null;
  topModel: string | null;
}

function pct(numerator: number, denominator: number): number {
  return Math.round((numerator / denominator) * 1000) / 10;
}

/** Adoption Score: one number a product owner can cite in a slide.
 * 60% reach (of the tenant's active users, how many touched this agent) +
 * 40% 1-week retention (of those who tried it, who came back) -- both
 * already meaningful 0-100 percentages, no arbitrary "engagement depth"
 * cap invented. Retention is inapplicable for a brand-new agent (no cohort
 * has reached +1 week yet), so the score falls back to reach alone rather
 * than silently scoring the missing half as zero. */
export function computeAdoptionScore(
  activeUsers: number | null,
  tenantUserCount: number,
  retentionPct: number | null,
): { score: number; reachPct: number; basis: "reach_and_retention" | "reach_only" } | null {
  if (tenantUserCount <= 0 || activeUsers === null) return null;
  const reachPct = Math.min(100, pct(activeUsers, tenantUserCount));
  if (retentionPct === null) {
    return { score: Math.round(reachPct), reachPct, basis: "reach_only" };
  }
  return { score: Math.round(0.6 * reachPct + 0.4 * retentionPct), reachPct, basis: "reach_and_retention" };
}

export function scoreTier(score: number): ScoreTier {
  if (score >= 70) return "success";
  if (score >= 40) return "warning";
  return "danger";
}

const TIER_LABEL_KEY: Record<ScoreTier, string> = {
  success: "analytics.scoreStrong",
  warning: "analytics.scoreModerate",
  danger: "analytics.scoreLow",
};

export function buildLeaderboard(inputs: {
  agents: AgentLabel[];
  adoptionSummary: AdoptionSummaryPoint[];
  tenantUserCount: number;
  feedback: FeedbackTrendPoint[];
  errors: ErrorRatePoint[];
  retention: RetentionPoint[];
  modelBreakdown: AgentModelBreakdown[];
}): LeaderboardRow[] {
  const { agents, adoptionSummary, tenantUserCount, feedback, errors, retention, modelBreakdown } = inputs;

  return agents
    .map((a) => {
      const summary = adoptionSummary.find((p) => p.agent_slug === a.slug);
      const activeUsers = summary ? summary.active_users : null;
      const conversations = summary ? summary.conversations : null;

      const feedbackRows = feedback.filter((p) => p.agent_slug === a.slug);
      const totalUp = feedbackRows.reduce((sum, p) => sum + p.thumbs_up, 0);
      const totalDown = feedbackRows.reduce((sum, p) => sum + p.thumbs_down, 0);
      const upRatePct = totalUp + totalDown > 0 ? pct(totalUp, totalUp + totalDown) : null;

      const errorRows = errors.filter((p) => p.agent_slug === a.slug);
      const totalTurns = errorRows.reduce((sum, p) => sum + p.total, 0);
      const totalErrors = errorRows.reduce((sum, p) => sum + p.errors, 0);
      const errorRatePct = totalTurns > 0 ? pct(totalErrors, totalTurns) : null;

      const retentionRow = retention.find((p) => p.agent_slug === a.slug && p.weeks_since_first_use === 1);
      const retentionPct = retentionRow ? retentionRow.retained_pct : null;

      const agentModels = modelBreakdown.filter((m) => m.agent_slug === a.slug);
      const topModel =
        agentModels.length > 0
          ? agentModels.reduce((best, m) => (m.requests > best.requests ? m : best)).model
          : null;
      const credits = agentModels.length > 0 ? agentModels.reduce((sum, m) => sum + m.credits, 0) : null;

      const adoption = computeAdoptionScore(activeUsers, tenantUserCount, retentionPct);

      return {
        slug: a.slug,
        name: a.name || a.slug,
        activeUsers,
        conversations,
        tenantUserCount,
        reachPct: adoption ? adoption.reachPct : null,
        upRatePct,
        errorRatePct,
        retentionPct,
        retentionCohortSize: retentionRow ? retentionRow.cohort_size : 0,
        adoptionScore: adoption ? adoption.score : null,
        adoptionScoreBasis: adoption ? adoption.basis : null,
        credits,
        topModel,
      };
    })
    .sort((a, b) => (b.adoptionScore ?? -1) - (a.adoptionScore ?? -1));
}

function buildSeries<T extends { agent_slug: string; date: string }>(
  agents: AgentLabel[],
  points: T[],
  toY: (p: T) => number,
): ChartSeries[] {
  return agents
    .map((a) => ({
      key: a.slug,
      label: a.name || a.slug,
      points: points.filter((p) => p.agent_slug === a.slug).map((p) => ({ x: p.date, y: toY(p) })),
    }))
    .filter((s) => s.points.length > 0);
}

export default function AdminAnalyticsPage() {
  const { t } = useTranslation("admin");
  const [days, setDays] = useState(30);
  const [agents, setAgents] = useState<AgentLabel[]>([]);
  const [adoption, setAdoption] = useState<AdoptionPoint[]>([]);
  const [adoptionSummary, setAdoptionSummary] = useState<AdoptionSummaryPoint[]>([]);
  const [tenantUserCount, setTenantUserCount] = useState(0);
  const [modelBreakdown, setModelBreakdown] = useState<AgentModelBreakdown[]>([]);
  const [feedback, setFeedback] = useState<FeedbackTrendPoint[]>([]);
  const [errors, setErrors] = useState<ErrorRatePoint[]>([]);
  const [retention, setRetention] = useState<RetentionPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const fetchIdRef = useRef(0);

  const fetchAll = useCallback(async () => {
    const requestId = ++fetchIdRef.current;
    setLoading(true);
    setError(null);
    try {
      const weeks = Math.max(4, Math.floor(days / 7));
      const [ag, ad, asum, mb, fb, er, rt] = await Promise.all([
        api.getAgentLabels(),
        api.getAdoption({ days }),
        api.getAdoptionSummary({ days }),
        api.getModelBreakdownByAgent(),
        api.getFeedbackTrend({ days }),
        api.getErrorRate({ days }),
        api.getRetention({ weeks }),
      ]);
      if (requestId !== fetchIdRef.current) return;
      setAgents(ag);
      setAdoption(ad);
      setAdoptionSummary(asum.by_agent);
      setTenantUserCount(asum.tenant_user_count);
      setModelBreakdown(mb);
      setFeedback(fb);
      setErrors(er);
      setRetention(rt);
      setLoaded(true);
    } catch (e: any) {
      if (requestId !== fetchIdRef.current) return;
      setError(e.message || t("analytics.loadFailed"));
    } finally {
      if (requestId === fetchIdRef.current) setLoading(false);
    }
  }, [days]);

  useEffect(() => {
    fetchAll();
  }, [fetchAll]);

  if (loading && !loaded) {
    return (
      <div className="flex items-center justify-center py-20">
        <RefreshCw className="h-5 w-5 animate-spin text-tertiary" />
      </div>
    );
  }

  const rows = buildLeaderboard({ agents, adoptionSummary, tenantUserCount, feedback, errors, retention, modelBreakdown });
  const totalMessages = adoptionSummary.reduce((sum, row) => sum + row.conversations, 0);
  const totalCredits = modelBreakdown.reduce((sum, row) => sum + row.credits, 0);
  const statCards = [
    { label: t("analytics.statMessages"), value: totalMessages },
    { label: t("analytics.statAgents"), value: agents.length },
    { label: t("analytics.statCredits"), value: totalCredits },
    { label: t("analytics.statUsers"), value: tenantUserCount },
  ];
  const adoptionSeries = buildSeries(agents, adoption, (p) => p.active_users);
  const feedbackSeries = buildSeries(agents, feedback, (p) =>
    p.thumbs_up + p.thumbs_down > 0 ? pct(p.thumbs_up, p.thumbs_up + p.thumbs_down) : 0
  );
  const errorSeries = buildSeries(agents, errors, (p) => (p.total > 0 ? pct(p.errors, p.total) : 0));
  const retentionSeries: ChartSeries[] = agents
    .map((a) => ({
      key: a.slug,
      label: a.name || a.slug,
      points: retention
        .filter((p) => p.agent_slug === a.slug)
        .sort((x, y) => x.weeks_since_first_use - y.weeks_since_first_use)
        .map((p) => ({ x: String(p.weeks_since_first_use), y: p.retained_pct })),
    }))
    .filter((s) => s.points.length > 0);

  return (
    <div className="space-y-4">
      <AdminPageHeader title={t("analytics.title")} description={t("analytics.description")}>
        <div className="flex items-center gap-2">
          <Select value={days} onChange={(e) => setDays(Number(e.target.value))} className="h-8 w-auto text-xs">
            {DAY_OPTIONS.map((d) => (
              <option key={d} value={d}>
                {t(`analytics.days${d}`)}
              </option>
            ))}
          </Select>
          <Button variant="secondary" onClick={fetchAll}>
            <RefreshCw className="h-3.5 w-3.5" />
            {t("analytics.refresh")}
          </Button>
        </div>
      </AdminPageHeader>

      {error && (
        <div className="flex items-center gap-2 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        {statCards.map((stat) => (
          <div key={stat.label} className="rounded-[14px] border border-line bg-card p-4 shadow-sm">
            <p className="text-[11.5px] text-tertiary">{stat.label}</p>
            <p className="mt-2 text-2xl font-semibold tracking-tight text-primary tabular-nums">
              {stat.value.toLocaleString()}
            </p>
          </div>
        ))}
      </div>

      <Card padding="sm" className={loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
        <h3 className="mb-1 text-sm font-semibold text-primary">{t("analytics.leaderboardTitle")}</h3>
        <p className="mb-4 text-xs text-tertiary">{t("analytics.leaderboardHint")}</p>
        {rows.length === 0 ? (
          <p className="py-8 text-center text-sm text-tertiary">{t("analytics.noAgents")}</p>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <THead>
                <TH>{t("analytics.colAgent")}</TH>
                <TH align="right">
                  <span className="inline-flex items-center justify-end gap-1">
                    {t("analytics.colAdoptionScore")}
                    <InfoHint text={t("analytics.colAdoptionScoreInfo")} />
                  </span>
                </TH>
                <TH align="right">
                  <span className="inline-flex items-center justify-end gap-1">
                    {t("analytics.colUpRate")}
                    <InfoHint text={t("analytics.colUpRateInfo")} />
                  </span>
                </TH>
                <TH align="right">
                  <span className="inline-flex items-center justify-end gap-1">
                    {t("analytics.colErrorRate")}
                    <InfoHint text={t("analytics.colErrorRateInfo")} />
                  </span>
                </TH>
                <TH align="right">
                  <span className="inline-flex items-center justify-end gap-1">
                    {t("analytics.colRetention")}
                    <InfoHint text={t("analytics.colRetentionInfo")} />
                  </span>
                </TH>
                <TH align="right">
                  <span className="inline-flex items-center justify-end gap-1">
                    {t("analytics.colCredits")}
                    <InfoHint text={t("analytics.colCreditsInfo")} />
                  </span>
                </TH>
                <TH>{t("analytics.colTopModel")}</TH>
              </THead>
              <tbody>
                {rows.map((r) => (
                  <TRow key={r.slug} className="hover:bg-hover">
                    <TCell className="font-medium text-primary">{r.name}</TCell>
                    <TCell align="right">
                      {r.adoptionScore !== null ? (
                        <HoverTip
                          align="end"
                          text={
                            r.adoptionScoreBasis === "reach_only"
                              ? t("analytics.scoreHintReachOnly", {
                                  active: r.activeUsers,
                                  total: r.tenantUserCount,
                                  reach: r.reachPct,
                                })
                              : t("analytics.scoreHintFull", {
                                  active: r.activeUsers,
                                  total: r.tenantUserCount,
                                  reach: r.reachPct,
                                  retention: r.retentionPct,
                                })
                          }
                        >
                          <Tag variant={scoreTier(r.adoptionScore)} dot>
                            <span className="tabular-nums">{r.adoptionScore}</span> · {t(TIER_LABEL_KEY[scoreTier(r.adoptionScore)])}
                          </Tag>
                        </HoverTip>
                      ) : (
                        <span className="text-secondary">—</span>
                      )}
                    </TCell>
                    <TCell align="right" numeric className="text-secondary">
                      {r.upRatePct !== null ? `${r.upRatePct}%` : "—"}
                    </TCell>
                    <TCell align="right" numeric className="text-secondary">
                      {r.errorRatePct !== null ? `${r.errorRatePct}%` : "—"}
                    </TCell>
                    <TCell align="right" numeric className="text-secondary">
                      {r.retentionPct !== null ? (
                        <HoverTip align="end" text={t("analytics.cohortSizeHint", { count: r.retentionCohortSize })}>
                          <span className="cursor-help">{r.retentionPct}%</span>
                        </HoverTip>
                      ) : (
                        "—"
                      )}
                    </TCell>
                    <TCell align="right" numeric className="text-secondary">{r.credits ?? "—"}</TCell>
                    <TCell className="text-secondary">{r.topModel ?? "—"}</TCell>
                  </TRow>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </Card>

      <Card padding="sm" className={loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
        <h3 className="mb-4 flex items-center gap-1.5 text-sm font-semibold text-primary">
          {t("analytics.adoptionChartTitle")}
          <InfoHint text={t("analytics.adoptionChartInfo")} />
        </h3>
        {adoptionSeries.length > 0 ? (
          <MultiSeriesChart series={adoptionSeries} />
        ) : (
          <p className="py-10 text-center text-sm text-tertiary">{t("analytics.noChartData")}</p>
        )}
      </Card>

      <Card padding="sm" className={loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
        <h3 className="mb-4 flex items-center gap-1.5 text-sm font-semibold text-primary">
          {t("analytics.feedbackChartTitle")}
          <InfoHint text={t("analytics.feedbackChartInfo")} />
        </h3>
        {feedbackSeries.length > 0 ? (
          <MultiSeriesChart series={feedbackSeries} unit="percent" />
        ) : (
          <p className="py-10 text-center text-sm text-tertiary">{t("analytics.noChartData")}</p>
        )}
      </Card>

      <Card padding="sm" className={loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
        <h3 className="mb-4 flex items-center gap-1.5 text-sm font-semibold text-primary">
          {t("analytics.errorChartTitle")}
          <InfoHint text={t("analytics.errorChartInfo")} />
        </h3>
        {errorSeries.length > 0 ? (
          <MultiSeriesChart series={errorSeries} unit="percent" />
        ) : (
          <p className="py-10 text-center text-sm text-tertiary">{t("analytics.noChartData")}</p>
        )}
      </Card>

      <Card padding="sm" className={loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
        <h3 className="mb-4 flex items-center gap-1.5 text-sm font-semibold text-primary">
          {t("analytics.retentionChartTitle")}
          <InfoHint text={t("analytics.retentionChartInfo")} />
        </h3>
        {retentionSeries.length > 0 ? (
          <MultiSeriesChart series={retentionSeries} unit="percent" />
        ) : (
          <p className="py-10 text-center text-sm text-tertiary">{t("analytics.noChartData")}</p>
        )}
      </Card>
    </div>
  );
}
