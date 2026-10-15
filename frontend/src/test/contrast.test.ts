import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync("src/index.css", "utf8");
function luminance(hex: string) {
  const values = hex.match(/[a-f\d]{2}/gi)!.map((c) => Number.parseInt(c, 16) / 255).map((v) => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2];
}
function ratio(a: string, b: string) {
  const l = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (l[0] + 0.05) / (l[1] + 0.05);
}
describe("Text contrast tokens", () => {
  for (const selector of [":root, .light", ".dark"]) {
    const block = css.slice(css.indexOf(`${selector} {`)).split("}")[0];
    const token = (name: string) => block.match(new RegExp(`--${name}: (#[a-f\\d]{6});`, "i"))![1];
    for (const foreground of ["primary", "secondary", "tertiary", "brand", "brand-hover", "success", "danger", "warning", "accent-gold"]) {
      for (const background of ["canvas", "app-surface", "card", "hover", "popover", "soft"]) {
        it(`${selector} ${foreground} on ${background} meets 4.5:1 for ordinary text`, () => {
          expect(ratio(token(foreground), token(background))).toBeGreaterThanOrEqual(4.5);
        });
      }
    }
  }
  for (const name of ["action", "action-hover", "success-action", "danger-action"]) {
    it(`${name} keeps white button labels readable`, () => {
      const color = css.match(new RegExp(`--color-${name}: (#[a-f\\d]{6});`, "i"))![1];
      expect(ratio(color, "#ffffff")).toBeGreaterThanOrEqual(4.5);
    });
  }
});
