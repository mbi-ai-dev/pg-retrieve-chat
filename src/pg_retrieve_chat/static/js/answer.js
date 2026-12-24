// One answer: its steps, its text with numbered sources, and the list of the sources.
import { mark, render, renderTitle, replaceMarks, unmarked } from "./render.js";

const NAMES = {
  list_collections: "Looked at the collections", list_documents: "Listed documents",
  outline: "Looked at the contents", pin: "Kept a source at hand", unpin: "Put a source away",
};
const REASONS = {
  cancelled: "Stopped. The answer is incomplete.",
  max_duration: "The time for one answer was over. The answer is incomplete.",
  max_output_tokens: "The answer became too long and was cut.",
  max_steps: "The search was ended after many steps. The answer may be incomplete.",
  max_tool_calls: "The search was ended after many steps. The answer may be incomplete.",
};

const parse = (text) => { try { return JSON.parse(text); } catch { return {}; } };
const el = (tag, props = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
};

function step(item) {
  const asked = parse(item.arguments), got = parse(item.output || "null") || {};
  let text = NAMES[item.name];
  if (item.name === "search") {
    const terms = [asked.vec, asked.lex, asked.query].flat().filter(Boolean);
    text = `Searched: ${terms[0] || "the collections"}`;
  } else if (item.name === "get_chunk" || item.name === "get_document") {
    const section = (got.heading_path || []).at(-1);
    text = got.title ? `Read: ${got.title}${section ? `, ${section}` : ""}` : "Reading";
  } else if (!text) text = `Asked ${item.server_label}: ${item.name}`;
  const failed = item.status === "failed";
  return el("li", { className: failed ? "failed" : "" }, failed ? `${text} (failed)` : text);
}

const place = (s) => {
  if (!s.pages) return s.server === "core" ? "" : s.server;
  const [a, b] = s.pages;
  return a === b ? `PDF page ${a}` : `PDF pages ${a}–${b}`;
};

/** An answer that is redrawn as its items change. `onSource(source, sentence)` opens one. */
export class Answer {
  constructor(onSource) {
    this.items = [];
    this.status = "in_progress";
    this.reason = null;
    this.error = null;
    this.sources = []; // in the order of their numbers
    this.onSource = onSource;
    this.box = el("div", { className: "a" });
    this.details = el("details", { open: true });
    this.body = el("div");
    this.box.append(this.details, this.body);
    this.waiting = 0;
  }

  on(event) {
    const at = event.output_index;
    switch (event.type) {
      case "response.output_item.added":
      case "response.output_item.done":
        this.items[at] = event.item;
        break;
      case "response.content_part.added":
        this.items[at].content = [{ ...event.part, annotations: [] }];
        break;
      case "response.output_text.delta":
        this.items[at].content[0].text += event.delta;
        break;
      case "response.output_text.annotation.added":
        this.items[at].content[0].annotations.push(event.annotation);
        break;
      case "response.completed":
      case "response.incomplete":
      case "response.failed":
        return this.finish(event.response);
      default:
        return;
    }
    this.later();
  }

  finish({ status, incomplete_details: why, error, output }) {
    if (output) this.items = output;
    this.status = status;
    this.reason = why?.reason;
    this.error = error?.message;
    this.draw();
  }

  /** At most one drawing per frame, however fast the events come. */
  later() {
    this.waiting ||= requestAnimationFrame(() => this.draw());
  }

  draw() {
    cancelAnimationFrame(this.waiting);
    this.waiting = 0;
    const steps = this.items.filter((i) => i?.type === "mcp_call");
    const texts = this.items.filter((i) => i?.type === "message" && i.content?.[0]?.text);
    const running = this.status === "in_progress";
    const working = running && !texts.length;
    if (working !== this.working) this.details.open = working; // else as the user left it
    this.working = working;
    this.details.hidden = !steps.length && !working;
    const count = steps.length === 1 ? "1 step" : `${steps.length} steps`;
    this.details.replaceChildren(
      el("summary", {}, working ? "Working …" : count), el("ol", {}, ...steps.map(step)));
    this.sources = [];
    const parts = texts.map((i) => this.text(i.content[0]));
    const said = this.error || REASONS[this.reason];
    if (said) parts.push(el("p", { className: this.error ? "failed" : "" }, el("em", {}, said)));
    if (!running && this.sources.length) parts.push(this.list());
    if (!running && texts.length)
      parts.push(el("button", { className: "act", onclick: () => this.copy() }, "Copy answer with sources"));
    this.body.replaceChildren(...parts);
  }

  /** The number of a source: the same for each passage on the same pages of a document. */
  number(annotation) {
    const s = { ...annotation.pg_retrieve, url: annotation.url, title: annotation.title };
    const key = s.server === "core" ? JSON.stringify([s.collection, s.doc_id, s.pages || s.handle]) : s.handle;
    let at = this.sources.findIndex((x) => x.key === key);
    if (at < 0) at = this.sources.push({ key, source: s, sentence: "" }) - 1;
    return { at, source: s };
  }

  text({ text, annotations = [] }) {
    const chars = Array.from(text); // the agent counts characters, not UTF-16 units
    const cited = [];
    let out = "", pos = 0, before = -1;
    for (const note of [...annotations].sort((a, b) => a.start_index - b.start_index)) {
      if (note.start_index < pos || !note.pg_retrieve) continue;
      const between = unmarked(chars.slice(pos, note.start_index).join(""));
      const { at, source } = this.number(note);
      out += between;
      const sentence = out.replace(/\uE000\d+\uE001/g, "").split(/\n\s*\n|\n(?=[-*|] ?)/).at(-1).slice(-400);
      this.sources[at].sentence ||= sentence;
      if (between.trim() || at !== before) out += mark(cited.push({ at, source, sentence }) - 1);
      before = at;
      pos = note.end_index;
    }
    out += unmarked(chars.slice(pos).join(""));
    const box = render(out);
    replaceMarks(box, (n) => {
      const c = cited[n];
      if (!c) return null;
      const label = `Source ${c.at + 1}: ${c.source.title || ""} ${place(c.source)}`.trim();
      const button = el("button", { className: "c", title: label, onclick: () => this.show(c.source, c.sentence, button) }, String(c.at + 1));
      button.setAttribute("aria-label", label);
      return button;
    });
    return box;
  }

  show(source, sentence, button) {
    for (const b of document.querySelectorAll(".c.on")) b.classList.remove("on");
    button?.classList.add("on");
    this.onSource(source, sentence);
  }

  list() {
    return el("ul", { className: "src" }, ...this.sources.map(({ source, sentence }, i) =>
      el("li", {}, el("button", { onclick: () => this.show(source, sentence) },
        el("b", {}, String(i + 1)), el("span", {}, ...renderTitle(source.title || source.doc_id)),
        el("i", {}, place(source))))));
  }

  /** The answer as Markdown, with the sources as a list. */
  plain() {
    const keys = [];
    const texts = this.items.filter((i) => i?.type === "message").map(({ content: [c] }) => {
      const chars = Array.from(c.text);
      for (const note of [...(c.annotations || [])].sort((a, b) => b.start_index - a.start_index))
        chars.splice(note.start_index, note.end_index - note.start_index, `[${this.number(note).at + 1}]`);
      return chars.join("").replace(/(\[\d+\])\1+/g, "$1");
    });
    for (const [i, { source }] of this.sources.entries())
      keys.push(`[${i + 1}] ${[source.title, place(source), source.url].filter(Boolean).join(", ")}`);
    return [...texts, keys.join("\n")].filter(Boolean).join("\n\n");
  }

  async copy() {
    let said = "Copied.";
    try { await navigator.clipboard.writeText(this.plain()); } catch { said = "The browser did not allow copying."; }
    this.box.dispatchEvent(new CustomEvent("say", { bubbles: true, detail: said }));
  }
}
