import { useTheme } from "@/stores/theme";

/**
 * The Sovren mark, in the variant that suits the active theme.
 *
 * References the SVGs in public/ rather than inlining their paths: the mark is
 * fixed multi-colour artwork, so inlining bought nothing but a second copy to
 * keep in sync — and that copy silently went stale the first time the logo was
 * redrawn. Re-export from Inkscape over the files below and every usage updates.
 *
 *   public/Sovren_logo.svg       indigo — for light backgrounds
 *   public/Sovren_logo_dark.svg  greyscale — for dark backgrounds
 */
export default function SovrenMark({ className = "h-8 w-8" }: { className?: string }) {
  const theme = useTheme((s) => s.theme);
  const src = theme === "dark" ? "/Sovren_logo_dark.svg" : "/Sovren_logo.svg";

  return (
    <img src={src} alt="Sovren" className={`${className} object-contain`} draggable={false} />
  );
}
