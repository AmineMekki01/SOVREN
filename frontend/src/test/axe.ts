import axe from "axe-core";
import { expect } from "vitest";

/** DOM checks only: jsdom has no layout/paint engine, so contrast is checked separately. */
export async function expectAccessible(element: HTMLElement) {
  const results = await axe.run(element, {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"] },
    rules: { "color-contrast": { enabled: false } },
  });
  const violations = results.violations.map(({ id, nodes }) => ({ id, targets: nodes.map((node) => ({ target: node.target, reason: node.failureSummary })) }));
  expect(violations, JSON.stringify(violations, null, 2)).toEqual([]);
}
