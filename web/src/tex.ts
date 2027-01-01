// LaTeX that KaTeX does not know but that papers use: commands of common packages, mapped to what
// KaTeX has. Nothing here belongs to one paper or one experiment (docs/spec.md 6).

const MACROS: Record<string, string> = {
  // boxes and fonts
  "\\mbox": "\\text{#1}", "\\textsc": "\\text{#1}", "\\textsl": "\\textit{#1}", "\\textsubscript": "_{\\text{#1}}",
  "\\mathup": "\\mathrm{#1}", "\\mathds": "\\mathbb{#1}", "\\mathbbm": "\\mathbb{#1}", "\\mathbbmss": "\\mathbb{#1}",
  "\\centering": "", "\\textasciicircum": "\\char`\\^", "\\mathsection": "\\text{\\S}",
  "\\nicefrac": "{}^{#1}\\!/_{#2}", "\\sfrac": "{}^{#1}\\!/_{#2}",
  // physics
  "\\absolutevalue": "\\left|#1\\right|", "\\abs": "\\left|#1\\right|", "\\norm": "\\left\\|#1\\right\\|",
  "\\expectationvalue": "\\left\\langle #1\\right\\rangle", "\\expval": "\\left\\langle #1\\right\\rangle",
  "\\evaluated": "\\left.#1\\right|", "\\eval": "\\left.#1\\right|", "\\commutator": "\\left[#1,#2\\right]",
  "\\anticommutator": "\\left\\{#1,#2\\right\\}", "\\imaginary": "\\operatorname{Im}", "\\real": "\\operatorname{Re}",
  "\\order": "\\mathcal{O}\\left(#1\\right)", "\\crossproduct": "\\times", "\\dotproduct": "\\cdot",
  "\\differential": "\\mathrm{d}", "\\dd": "\\mathrm{d}", "\\ifrac": "#1/#2",
  "\\derivative": "\\@ifstar{\\pgrflatderivative}{\\pgrderivative}",
  "\\pgrderivative": "\\frac{\\mathrm{d}#1}{\\mathrm{d}#2}", "\\pgrflatderivative": "\\mathrm{d}#1/\\mathrm{d}#2",
  // units
  "\\arcsec": "''", "\\arcmin": "'", "\\micro": "\\mu", "\\textmu": "\\text{μ}", "\\lambdabar": "\\bar{\\lambda}", "\\SIUnitSymbolMicro": "\\mu", "\\SIUnitSymbolOhm": "\\Omega",
  "\\SIUnitSymbolDegree": "^{\\circ}", "\\SIUnitSymbolCelsius": "^{\\circ}\\mathrm{C}", "\\SIUnitSymbolAngstrom": "\\text{Å}",
  // upright Greek letters (upgreek)
  ...Object.fromEntries(
    ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi chi psi omega " +
      "varepsilon vartheta varpi varrho varsigma varphi").split(" ").map((name) => [`\\up${name}`, `\\${name}`])),
  ...Object.fromEntries(
    "Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split(" ").map((name) => [`\\Up${name.toLowerCase()}`, `\\${name}`])),
};

/** A copy each time: a formula can change the table it is given (`\gdef`). */
export const macros = () => ({ ...MACROS });

/** What no macro can do. */
export const prepare = (tex: string) =>
  tex
    // a symbol alone in a text group, as siunitx leaves it: `\text{\times}`
    .replace(/\\text\{\s*(\\(?:times|cdot|pm|mp|sim|approx|leq?|geq?|mu|circ|ell|Omega))\s*\}/g, "{$1}")
    // a colour by numbers or an empty position, which KaTeX does not read
    .replace(/\\color\s*\[[^\]]*\]\s*\{[^{}]*\}/g, "")
    .replace(/(\\begin\{array\})\s*\[[^\]]*\]/g, "$1");
