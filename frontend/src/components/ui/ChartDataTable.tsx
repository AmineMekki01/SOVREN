import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Table } from "./Table";

type Cell = string | number | boolean | null | undefined;

/** A native disclosure gives every chart a keyboard and screen-reader data alternative. */
export default function ChartDataTable({ columns, rows, caption }: { columns: string[]; rows: Cell[][]; caption?: string }) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  return <details className="mt-3 border-t border-line pt-2" onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary tabIndex={0} className="cursor-pointer px-2 py-1 text-xs font-medium text-secondary">{t("a11y.viewChartData")}</summary>
    {expanded && <Table minWidth="24rem">
      <caption className="px-3 py-2 text-left text-sm font-medium text-primary">{caption ?? t("a11y.chartData")}</caption>
      <thead><tr>{columns.map((column, index) => <th scope="col" key={index} className="px-3 py-2 text-left text-xs font-semibold text-secondary">{column}</th>)}</tr></thead>
      <tbody>{rows.map((row, index) => <tr key={index} className="border-t border-line">{row.map((cell, i) => <td key={i} className="px-3 py-2 text-xs text-primary">{cell == null ? "—" : String(cell)}</td>)}</tr>)}</tbody>
    </Table>}
  </details>;
}

/** Preserve source values, including heatmap cells; never infer metrics from chart pixels. */
export function plotlyTableRows(traces: unknown[]): Cell[][] {
  const rows: Cell[][] = [];
  const cell = (value: unknown): Cell => value == null ? null : typeof value === "object" ? JSON.stringify(value) : String(value);
  for (const [index, raw] of traces.entries()) {
    if (!raw || typeof raw !== "object") continue;
    const trace = raw as Record<string, unknown>;
    const name = cell(trace.name) ?? `${index + 1}`;
    const fields = Object.entries(trace).filter(([, value]) => Array.isArray(value));
    const count = Math.max(0, ...fields.map(([, value]) => (value as unknown[]).length));
    for (let i = 0; i < count; i++) {
      const values = fields.map(([key, value]) => `${key}: ${String(cell((value as unknown[])[i]) ?? "—")}`).join("; ");
      rows.push([name, i + 1, values]);
    }
    if (!count) rows.push([name, 1, Object.entries(trace).map(([key, value]) => `${key}: ${cell(value)}`).join("; ")]);
  }
  return rows;
}
