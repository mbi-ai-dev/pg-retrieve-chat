// One question and its answer: the steps, the text with numbered sources, the list of the sources.
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import type { Annotation, Item, Outcome, Part, Source, StreamEvent } from "./api";
import { Nodes } from "./nodes";
import { mark, render, renderTitle, replaceMarks, unmarked } from "./render";
import { CopySign } from "./signs";

const NAMES: Record<string, string> = {
  list_collections: "Looked at the collections", list_documents: "Listed documents",
  outline: "Looked at the contents", pin: "Kept a source at hand", unpin: "Put a source away",
};
const REASONS: Record<string, string> = {
  cancelled: "Stopped. The answer is incomplete.",
  max_duration: "The time for one answer was over. The answer is incomplete.",
  max_output_tokens: "The answer became too long and was cut.",
  max_steps: "The search was ended after many steps. The answer may be incomplete.",
  max_tool_calls: "The search was ended after many steps. The answer may be incomplete.",
};
/** Why a tool call failed, by the code its error begins with. */
const FAILURES: Record<string, string> = {
  no_section: "no such section", no_page: "no such page", no_pages: "it has no page numbers",
  out_of_range: "no such lines", not_found: "not found", ambiguous: "it is in several collections",
  superseded: "replaced by a newer version", invalid: "the request was not valid",
  unavailable: "the server did not answer", refused: "too many calls for one answer",
};

export type Show = (source: Source, sentence: string) => void;

/** A question and what has arrived of its answer. Components subscribe to it. */
export class Turn {
  readonly id = crypto.getRandomValues(new Uint32Array(2)).join("-");
  readonly question: string;
  items: Item[] = [];
  status = "in_progress";
  reason: string | undefined;
  error: string | undefined;
  private version = 0;
  private waiting = 0;
  private readonly readers = new Set<() => void>();

  constructor(question: string) {
    this.question = question;
  }

  readonly subscribe = (reader: () => void) => {
    this.readers.add(reader);
    return () => void this.readers.delete(reader);
  };
  readonly snapshot = () => this.version;

  on(event: StreamEvent) {
    const at = event.output_index;
    const part = () => this.items[at]?.content?.[0];
    switch (event.type) {
      case "response.output_item.added":
      case "response.output_item.done":
        this.items[at] = event.item;
        break;
      case "response.content_part.added":
        this.items[at] = { ...this.items[at], content: [{ ...event.part, annotations: [] }] };
        break;
      case "response.output_text.delta": {
        const text = part();
        if (text) text.text += event.delta;
        break;
      }
      case "response.output_text.annotation.added":
        part()?.annotations?.push(event.annotation);
        break;
      case "response.completed":
      case "response.incomplete":
      case "response.failed":
        if (event.response) this.finish(event.response);
        return;
      default:
        return;
    }
    // at most one drawing per frame, however fast the events come
    this.waiting ||= requestAnimationFrame(() => this.changed());
  }

  finish({ status, incomplete_details: why, error, output }: Outcome) {
    if (output) this.items = output;
    this.status = status;
    this.reason = why?.reason;
    this.error = error?.message;
    this.changed();
  }

  private changed() {
    cancelAnimationFrame(this.waiting);
    this.waiting = 0;
    this.version++;
    for (const reader of this.readers) reader();
  }
}

// what the items say ----------------------------------------------------------------------

interface Asked { vec?: string | string[]; lex?: string | string[]; query?: string }
interface Wanted { doc_id?: unknown; section?: unknown; pages?: unknown }
interface Got { title?: string; heading_path?: string[] }

function parse<T extends object>(text: string | null | undefined): Partial<T> {
  try { return (JSON.parse(text || "null") as T | null) ?? {}; } catch { return {}; }
}

/** What a read asked for. The model wrote it, so anything may be in there. */
function wanted(item: Item): string {
  const { doc_id: doc, section, pages } = parse<Wanted>(item.arguments);
  if (typeof doc !== "string" || !doc) return "Reading";
  const { from, to } = (pages ?? {}) as { from?: unknown; to?: unknown };
  const where = typeof section === "string" || typeof section === "number" || Array.isArray(section)
    ? `, section ${[section].flat().join(", ")}`
    : typeof from !== "number" ? ""
      : typeof to === "number" && to !== from ? `, pages ${from}–${to}` : `, page ${from}`;
  return `Reading ${doc}${where}`;
}

function failure(item: Item): string {
  const said = item.error?.content;
  const code = typeof said === "string" ? /^[a-z_]+(?=:)/.exec(said)?.[0] : undefined;
  const why = code && Object.hasOwn(FAILURES, code) ? FAILURES[code] : undefined;
  return why ? ` (failed: ${why})` : " (failed)";
}

function stepText(item: Item): string {
  const name = item.name ?? "";
  if (name === "search") {
    const asked = parse<Asked>(item.arguments);
    return `Searched: ${[asked.vec, asked.lex, asked.query].flat().find(Boolean) || "the collections"}`;
  }
  if (name === "get_chunk" || name === "get_document") {
    const got = parse<Got>(item.output);
    const section = (got.heading_path || []).at(-1);
    return got.title ? `Read: ${got.title}${section ? `, ${section}` : ""}` : wanted(item);
  }
  return NAMES[name] ?? `Asked ${item.server_label}: ${name}`;
}

function Step({ item }: { item: Item }) {
  const failed = item.status === "failed";
  return <li className={failed ? "failed" : ""}>{stepText(item)}{failed && failure(item)}</li>;
}

const place = (s: Source) => {
  if (!s.pages) return s.server === "core" ? "" : (s.server ?? "");
  const [a, b] = s.pages;
  return a === b ? `PDF page ${a}` : `PDF pages ${a}–${b}`;
};

/** The short form for the list: the id of the document, with the page where it is known. */
const label = (s: Source) => {
  if (s.server !== "core") return s.server ?? "";
  if (!s.pages) return s.doc_id;
  const [a, b] = s.pages;
  return `${s.doc_id}:${a === b ? a : `${a}–${b}`}`;
};

/** The sources of an answer in the order of their numbers. */
class Sources {
  readonly list: { key: string; source: Source; sentence: string }[] = [];

  /** The place in the list: the same for each passage on the same pages of a document. */
  number(annotation: Annotation) {
    const source = { ...annotation.pg_retrieve, url: annotation.url, title: annotation.title } as Source;
    const key = source.server === "core"
      ? JSON.stringify([source.collection, source.doc_id, source.pages || source.handle])
      : String(source.handle);
    let at = this.list.findIndex((x) => x.key === key);
    if (at < 0) at = this.list.push({ key, source, sentence: "" }) - 1;
    return { at, source };
  }
}

function textOf({ text, annotations = [] }: Part, sources: Sources, show: Show): HTMLElement {
  const chars = Array.from(text); // the agent counts characters, not UTF-16 units
  const cited: { at: number; source: Source; sentence: string }[] = [];
  let out = "", pos = 0, before = -1;
  for (const note of [...annotations].sort((a, b) => a.start_index - b.start_index)) {
    if (note.start_index < pos || !note.pg_retrieve) continue;
    const between = unmarked(chars.slice(pos, note.start_index).join(""));
    const { at, source } = sources.number(note);
    out += between;
    const sentence = (out.replace(/\uE000\d+\uE001/g, "").split(/\n\s*\n|\n(?=[-*|] ?)/).at(-1) ?? "").slice(-400);
    sources.list[at]!.sentence ||= sentence;
    if (between.trim() || at !== before) out += mark(cited.push({ at, source, sentence }) - 1);
    before = at;
    pos = note.end_index;
  }
  out += unmarked(chars.slice(pos).join(""));
  const box = render(out);
  replaceMarks(box, (n) => {
    const c = cited[n];
    if (!c) return null;
    const name = `Source ${c.at + 1}: ${c.source.title || ""} ${label(c.source)}`.trim();
    const button = document.createElement("button");
    Object.assign(button, { className: "c", title: name, textContent: String(c.at + 1) });
    button.setAttribute("aria-label", name);
    button.onclick = () => {
      unlight();
      button.classList.add("on");
      show(c.source, c.sentence);
    };
    return button;
  });
  return box;
}

const unlight = () => {
  for (const b of document.querySelectorAll(".c.on")) b.classList.remove("on");
};

/** The answer as Markdown, with the sources as a list. */
function plain(items: Item[]): string {
  const sources = new Sources();
  const parts = items.filter((i) => i?.type === "message").flatMap((i) => i.content?.[0] ?? []);
  // numbered from the front, as on the page; put in from the back, so that places stay right
  for (const c of parts)
    for (const note of [...(c.annotations ?? [])].sort((a, b) => a.start_index - b.start_index))
      if (note.pg_retrieve) sources.number(note);
  const texts = parts.map((c) => {
    const chars = Array.from(c.text);
    for (const note of [...(c.annotations ?? [])].sort((a, b) => b.start_index - a.start_index))
      if (note.pg_retrieve)
        chars.splice(note.start_index, note.end_index - note.start_index, `[${sources.number(note).at + 1}]`);
    return chars.join("").replace(/(\[\d+\])\1+/g, "$1");
  });
  const keys = sources.list.map(({ source }, i) =>
    `[${i + 1}] ${[source.title, place(source), source.url].filter(Boolean).join(", ")}`);
  return [...texts, keys.join("\n")].filter(Boolean).join("\n\n");
}

// on the page -------------------------------------------------------------------------------

export function Answer({ turn, show, say }: { turn: Turn; show: Show; say: (text: string) => void }) {
  const version = useSyncExternalStore(turn.subscribe, turn.snapshot);
  const { texts, sources } = useMemo(() => {
    const sources = new Sources();
    const texts = turn.items
      .filter((i) => i?.type === "message")
      .flatMap((i) => i.content?.[0] ?? [])
      .filter((part) => part.text)
      .map((part) => [textOf(part, sources, show)]);
    return { texts, sources: sources.list };
  }, [turn, version, show]);

  const steps = turn.items.filter((i) => i?.type === "mcp_call");
  const running = turn.status === "in_progress";
  const working = running && !texts.length;
  const said = turn.error || REASONS[turn.reason ?? ""];
  const [open, setOpen] = useState(working);
  useEffect(() => setOpen(working), [working]); // else as the user left it

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(plain(turn.items));
      say("Copied.");
    } catch { say("The browser did not allow copying."); }
  };

  return (
    <div className="a">
      <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)} hidden={!steps.length && !working}>
        <summary>{working ? "Working …" : steps.length === 1 ? "1 step" : `${steps.length} steps`}</summary>
        <ol>{steps.map((item, i) => <Step key={i} item={item} />)}</ol>
      </details>
      <div>
        {texts.map((nodes, i) => <Nodes key={i} nodes={nodes} />)}
        {said && <p className={turn.error ? "failed" : ""}><em>{said}</em></p>}
        {!running && sources.length > 0 && (
          <ul className="src">
            {sources.map(({ key, source, sentence }, i) => (
              <li key={key}>
                <button type="button" onClick={() => { unlight(); show(source, sentence); }}>
                  <b>{i + 1}</b><Title text={source.title || source.doc_id} /><i>{label(source)}</i>
                </button>
              </li>
            ))}
          </ul>
        )}
        {!running && texts.length > 0 && (
          <button type="button" className="act" aria-label="Copy answer with sources" title="Copy answer with sources"
            onClick={copy}><CopySign /></button>
        )}
      </div>
    </div>
  );
}

/** A title on one line, with its formulas. */
export function Title({ text, as = "span" }: { text: string | undefined; as?: "span" | "h2" }) {
  const nodes = useMemo(() => renderTitle(text), [text]);
  return <Nodes as={as} nodes={nodes} />;
}
