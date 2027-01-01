// Markdown with formulas as page elements (docs/spec.md 6). The text is not trusted.
import DOMPurify from "dompurify";
import katex from "katex";
import "katex/dist/katex.min.css";
import MarkdownIt from "markdown-it";
import { macros, prepare } from "./tex";

const md = new MarkdownIt({ html: false, linkify: false, typographer: false });

// formulas: $..$, $$..$$, \(..\), \[..\] ------------------------------------------------

const FORMS: [open: string, close: string, block: boolean][] = [
  ["$$", "$$", true], ["\\[", "\\]", true], ["\\(", "\\)", false], ["$", "$", false],
];

function formula(source: string, at: number) {
  for (const [open, close, block] of FORMS) {
    if (!source.startsWith(open, at)) continue;
    const from = at + open.length;
    let end = source.indexOf(close, from);
    while (end > 0 && source[end - 1] === "\\" && close[0] === "$") end = source.indexOf(close, end + 1);
    if (end < 0) continue;
    const tex = source.slice(from, end);
    if (!tex.trim()) continue;
    // "costs $5 and $6" and "$5-$6" are not formulas, but "1.7 $\pm$1.1" and "$\eta $" are
    if (open === "$" && (/\n\s*\n/.test(tex) || (/^\s|\s$/.test(tex) && !/^\s*\\[a-zA-Z]/.test(tex))
      || (/\d/.test(source[end + 1] || "") && !/[\\^_]/.test(tex)))) continue;
    return { tex, block, end: end + close.length };
  }
  return null;
}

md.inline.ruler.before("escape", "formula", (state, silent) => {
  const found = formula(state.src, state.pos);
  if (!found || found.end > state.posMax) return false;
  if (!silent) {
    const token = state.push("formula", "", 0);
    token.content = found.tex;
    token.block = found.block;
  }
  state.pos = found.end;
  return true;
});

md.block.ruler.before("fence", "formula", (state, start, end, silent) => {
  const at = state.bMarks[start]! + state.tShift[start]!;
  const found = formula(state.src, at);
  if (!found?.block) return false;
  let last = start;
  while (last < end && state.eMarks[last]! < found.end) last++;
  if (last >= end || state.src.slice(found.end, state.eMarks[last]).trim()) return false;
  if (!silent) {
    const token = state.push("formula", "", 0);
    token.content = found.tex;
    token.block = true;
    token.map = [start, last + 1];
    state.line = last + 1;
  }
  return true;
}, { alt: ["paragraph"] });

// Typeset only after cleaning, so that KaTeX's own elements need no exception there.
md.renderer.rules.formula = (tokens, i) => {
  const { content, block, attrs } = tokens[i]!;
  const lines = attrs ? ` data-lines="${md.utils.escapeHtml(attrs[0]![1])}"` : "";
  return `<span class="${block ? "math-block" : "math"}"${lines}>${md.utils.escapeHtml(content)}</span>`;
};

// No picture is loaded from the text: its address could carry the conversation away.
// The source panel shows those that belong to the document, from the chat's own address (`render`).
md.renderer.rules.image = (tokens, i) =>
  `<span class="figure" data-link="${md.utils.escapeHtml(tokens[i]!.attrs?.find(([name]) => name === "src")?.[1] ?? "")}">[Figure: ${md.utils.escapeHtml(tokens[i]!.content || "without description")}]</span>`;

md.core.ruler.push("lines", (state) => {
  for (const token of state.tokens)
    if (token.map && token.level === 0 && token.nesting >= 0)
      token.attrSet("data-lines", `${token.map[0]}-${token.map[1]}`);
});

/** A title on one line, with its formulas. */
export const renderTitle = (text: string | undefined): Node[] => {
  const box = typeset(md.renderInline(text || ""));
  for (const link of box.querySelectorAll("a, .addr")) link.replaceWith(...(link.matches("a") ? link.childNodes : []));
  return [...box.childNodes];
};

/** The text as elements in a new `div`. `picture` gives the chat's address for a relative link. */
export function render(text: string, picture?: (link: string) => string): HTMLElement {
  const box = typeset(md.render(text));
  if (picture)
    for (const figure of box.querySelectorAll<HTMLElement>(".figure[data-link]")) {
      const link = figure.dataset.link!;
      if (/^(?:\/|[a-z][a-z0-9+.-]*:|$)/i.test(link)) continue; // another site, or not a file of the document
      const shown = document.createElement("img"), large = document.createElement("a"), instead = figure.textContent ?? "";
      shown.alt = instead;
      shown.loading = "lazy";
      shown.onerror = () => figure.replaceChildren(instead);
      shown.src = large.href = picture(link);
      large.target = "_blank";
      large.rel = "noopener";
      large.title = "Open the figure in a new tab";
      large.append(shown);
      figure.replaceChildren(large);
    }
  box.className = "md";
  return box;
}

function typeset(html: string): HTMLElement {
  const box = document.createElement("div");
  const cleaned = DOMPurify.sanitize(html, {
    RETURN_DOM_FRAGMENT: true, FORBID_TAGS: ["style", "img", "form", "input"], FORBID_ATTR: ["style", "id"],
  });
  if (cleaned) box.append(cleaned);
  for (const span of box.querySelectorAll<HTMLElement>(".math, .math-block")) {
    const source = span.textContent ?? "";
    const tex = source.replace(/\uE000\d+\uE001/g, "");
    const marks = source.match(/\uE000\d+\uE001/g);
    if (marks) span.after(marks.join(""));
    try {
      katex.render(prepare(tex), span, {
        displayMode: span.className === "math-block", throwOnError: false, trust: false, maxExpand: 500, macros: macros(),
      });
    } catch {
      span.textContent = tex;
    }
  }
  for (const link of box.querySelectorAll<HTMLAnchorElement>("a[href]")) {
    const href = link.getAttribute("href") ?? "";
    if (!/^https?:\/\//i.test(href)) {
      link.replaceWith(...link.childNodes);
      continue;
    }
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    if (link.textContent?.trim() !== href) {
      const address = document.createElement("span");
      address.className = "addr";
      address.textContent = ` (${new URL(href).host})`;
      link.after(address);
    }
  }
  return box;
}

/** Replace every marker of `mark(n)` by the element that `make(n)` gives, or nothing. */
export function replaceMarks(box: HTMLElement, make: (n: number) => Node | null): void {
  const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
  const found: Text[] = [];
  while (walker.nextNode()) {
    const node = walker.currentNode as Text;
    if (node.data.includes("\uE000")) found.push(node);
  }
  for (const node of found) {
    const pieces = node.data.split(/\uE000(\d+)\uE001/);
    node.replaceWith(...pieces.map((p, i) => (i % 2 ? make(Number(p)) : p)).filter((p): p is string | Node => p !== null && p !== ""));
  }
}

export const mark = (n: number) => `\uE000${n}\uE001`;
export const unmarked = (text: string) => text.replace(/[\uE000\uE001]/g, "");
