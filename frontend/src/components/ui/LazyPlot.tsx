import { Suspense, lazy, type ComponentProps } from "react";

const Plot = lazy(() => import("react-plotly.js"));

/** Plotly is several megabytes; load it only when a chart is actually shown. */
export default function LazyPlot(props: ComponentProps<typeof Plot>) {
  return <Suspense fallback={null}><Plot {...props} /></Suspense>;
}
