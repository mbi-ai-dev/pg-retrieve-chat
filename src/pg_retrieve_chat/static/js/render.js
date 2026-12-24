// Markdown with formulas as page elements (docs/spec.md 6). The text is not trusted.
import DOMPurify from "../vendor/purify.es.mjs";
import katex from "../vendor/katex.mjs";

const md = window.markdownit({ html: false, linkify: false, typographer: false });

// formulas: $..$, $$..$$, \(..\), \[..\] ------------------------------------------------

const FORMS = [
  ["$$", "$$", true], ["\\[", "\\]", true], ["\\(", "\\)", false], ["$", "$", false],
];

function formula(source, at) {
  for (const [open, close, block] of FORMS) {
    if (!source.startsWith(open, at)) continue;
    const from = at + open.length;
    let end = source.indexOf(close, from);
    while (end > 0 && source[end - 1] === "\\" && close[0] === "$") end = source.indexOf(close, end + 1);
    if (end < 0) continue;
    const tex = source.slice(from, end);
    if (!tex.trim()) continue;
    // "costs $5 and $6" is not a formula
    if (open === "$" && (/^\s|\s$|\n\s*\n/.test(tex) || /\d/.test(source[end + 1] || ""))) continue;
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
  const at = state.bMarks[start] + state.tShift[start];
  const found = formula(state.src, at);
  if (!found?.block) return false;
  let last = start;
  while (last < end && state.eMarks[last] < found.end) last++;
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
  const { content, block, attrs } = tokens[i];
  const lines = attrs ? ` data-lines="${md.utils.escapeHtml(attrs[0][1])}"` : "";
  return `<span class="${block ? "math-block" : "math"}"${lines}>${md.utils.escapeHtml(content)}</span>`;
};

// No picture is loaded from the text: its address could carry the conversation away.
md.renderer.rules.image = (tokens, i) =>
  `<span class="figure">[Figure: ${md.utils.escapeHtml(tokens[i].content || "without description")}]</span>`;

md.core.ruler.push("lines", (state) => {
  for (const token of state.tokens)
    if (token.map && token.level === 0 && token.nesting >= 0)
      token.attrSet("data-lines", `${token.map[0]}-${token.map[1]}`);
});

/** A title on one line, with its formulas. */
export const renderTitle = (text) => {
  const box = typeset(md.renderInline(text || ""));
  for (const link of box.querySelectorAll("a, .addr")) link.replaceWith(...(link.matches("a") ? link.childNodes : []));
  return box.childNodes;
};

/** The text as elements in a new `div`. */
export function render(text) {
  const box = typeset(md.render(text));
  box.className = "md";
  return box;
}

function typeset(html) {
  const box = document.createElement("div");
  box.append(DOMPurify.sanitize(html, {
    RETURN_DOM_FRAGMENT: true, FORBID_TAGS: ["style", "img", "form", "input"], FORBID_ATTR: ["style", "id"],
  }));
  for (const span of box.querySelectorAll(".math, .math-block")) {
    const tex = span.textContent.replace(/\uE000\d+\uE001/g, "");
    const marks = span.textContent.match(/\uE000\d+\uE001/g);
    if (marks) span.after(marks.join(""));
    try {
      katex.render(tex, span, {
        displayMode: span.className === "math-block", throwOnError: false, trust: false, maxExpand: 500,
      });
    } catch {
      span.textContent = tex;
    }
  }
  for (const link of box.querySelectorAll("a[href]")) {
    const href = link.getAttribute("href");
    if (!/^https?:\/\//i.test(href)) {
      link.replaceWith(...link.childNodes);
      continue;
    }
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    if (link.textContent.trim() !== href) {
      const address = document.createElement("span");
      address.className = "addr";
      address.textContent = ` (${new URL(href).host})`;
      link.after(address);
    }
  }
  return box;
}

/** Replace every marker of `mark(n)` by the element that `make(n)` gives, or nothing. */
export function replaceMarks(box, make) {
  const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
  const found = [];
  while (walker.nextNode()) if (walker.currentNode.data.includes("\uE000")) found.push(walker.currentNode);
  for (const node of found) {
    const pieces = node.data.split(/\uE000(\d+)\uE001/);
    node.replaceWith(...pieces.map((p, i) => (i % 2 ? make(Number(p)) : p)).filter((p) => p));
  }
}

export const mark = (n) => `\uE000${n}\uE001`;
export const unmarked = (text) => text.replace(/[\uE000\uE001]/g, "");
