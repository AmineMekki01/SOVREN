import { useTheme } from "@/stores/theme";

/**
 * The Sovren mark, in the variant that suits the active theme.
 *
 * References the SVGs in public/ rather than inlining their paths: the mark is
 * fixed multi-colour artwork, so inlining bought nothing but a second copy to
 * keep in sync — and that copy silently went stale the first time the logo was
 * redrawn. Re-export from Inkscape over the files below and every usage updates.
 *
 *   public/Sovren_icon_light.svg  ink + red — for light backgrounds
 *   public/Sovren_icon_dark.svg   off-white + red — for dark backgrounds
 *
 * The full wordmark lockups (icon + "Sovren" text, on their own baked-in
 * background) live at public/Sovren_lockup_light.svg and
 * public/Sovren_lockup_dark.svg — for standalone badge contexts (e.g. social
 * share previews), not this component, which composites the icon with
 * whatever text/background the call site already provides.
 */
export default function SovrenMark({
  className = "h-8 w-8",
  variant = "auto",
}: {
  className?: string;
  variant?: "auto" | "light" | "dark";
}) {
  const theme = useTheme((s) => s.theme);
  const src = variant === "dark"
    ? "/Sovren_icon_dark.svg"
    : variant === "light"
      ? "/Sovren_icon_light.svg"
      : theme === "dark"
        ? "/Sovren_icon_dark.svg"
        : "/Sovren_icon_light.svg";

  return (
    <img src={src} alt="Sovren" className={`${className} object-contain`} draggable={false} />
  );
}
