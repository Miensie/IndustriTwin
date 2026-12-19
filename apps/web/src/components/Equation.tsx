import katex from "katex";

/** Équation rendue par KaTeX en HTML + MathML (lu par les lecteurs d'écran, docs/05 §4.3). */
export function Equation({
  tex,
  display = true,
}: {
  tex: string;
  display?: boolean;
}) {
  const html = katex.renderToString(tex, {
    output: "htmlAndMathml",
    displayMode: display,
    throwOnError: false,
  });
  // La source LaTeX vient de sim-core (bibliothèque de modèles du serveur), pas d'une saisie.
  return (
    <span
      className="overflow-x-auto"
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
