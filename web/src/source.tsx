// The source panel (docs/spec.md 3.1): a page as text or as PDF, or the ways to get it.
import type { PDFDocumentProxy } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Title } from "./answer";
import * as api from "./api";
import type { Session, Source } from "./api";
import { atLine, PageNumber, Pages, type GoTo, type Sheet } from "./pages";
import { render } from "./render";
import { CopySign } from "./signs";
import { Nodes } from "./nodes";

const VIEW = "pg-retrieve-chat.view";

/** A source to show; `sentence` is the text it was cited for. A new object opens it anew. */
export interface Shown {
  source: Source;
  sentence: string;
  /** The number of pages, where it is known from the start. */
  total?: number | null;
  /** The whole text of a document without pages. */
  whole?: string | null;
  /** The document, when it was looked up already. */
  about?: api.About;
}

type Content =
  | { kind: "loading" }
  | { kind: "whole"; box: HTMLElement }
  | { kind: "pages"; view: "text" | "pdf"; start: number; key: number }
  | { kind: "elsewhere"; why: string };

const FEW = 3; // sections; fewer are no list of contents
const ABSTRACT = /^\W*(?:abstract|summary|r[ée]sum[ée]|zusammenfassung|kurzfassung)\b/i;
const NARROW = "(max-width: 1000px)"; // as in style.css
const DRAWN = 12; // pages of a PDF that stay drawn

const pdfUrl = (s: Source, sites: string[]) =>
  s.url && sites.some((site) => s.url?.startsWith(site)) ? s.url : null;
const webUrl = (s: Source) => (s.url && /^https?:\/\//.test(s.url) ? s.url : null);
const version = (s: Source) => {
  const found = s.version && /\/pdf\/.*v(\d+)$/.exec(s.url ?? "");
  return found ? `version ${found[1]}` : "";
};

function savedView(): "text" | "pdf" {
  try { return localStorage.getItem(VIEW) === "pdf" ? "pdf" : "text"; } catch { return "text"; }
}

/** Shows one source. Give it a new `key` for each `shown`, so that it starts at the cited page. */
export function SourcePanel({ shown, settings, close, say, hidden, turned }: {
  shown: Shown; settings: Session; say: (text: string) => void; hidden: boolean;
  /** Without it the source has a tab of its own, which is what gets closed. */
  close?: () => void;
  /** Is told the page that is shown. */
  turned?: (page: number | null) => void;
}) {
  const { source, sentence } = shown;
  const id = useId(); // each tab of the page can have its own panel
  const [first, last] = source.pages ?? [null, null];
  const [page, setPage] = useState(first);
  const [total, setTotal] = useState<number | null>(shown.total ?? null);
  const [whole, setWhole] = useState<string | null>(shown.whole ?? null);
  const [lost, setLost] = useState(false); // the document has pages, but the cited one is not known
  const [view, setView] = useState(savedView);
  const [content, setContent] = useState<Content>({ kind: "loading" });
  const box = useRef<HTMLDivElement>(null);

  const [about, setAbout] = useState(shown.about);
  const asked = useRef<Promise<api.About> | null>(null); // once, for the reference and for the text
  const lookUp = useCallback(() =>
    (asked.current ??= shown.about ? Promise.resolve(shown.about) : api.about(source.collection, source.doc_id)),
  [shown.about, source]);
  const [address, setAddress] = useState(source.url); // a citation can lack it
  const pdf = pdfUrl({ ...source, url: address }, settings.pdf_sites);
  const figures = useCallback((on: number | null) => settings.pictures && source.server === "core"
    ? (link: string) => api.picture(source.collection, source.doc_id, on, link) : undefined, [settings.pictures, source]);
  const asPdf = view === "pdf" && pdf !== null && page !== null;
  const tell = useRef(turned);
  tell.current = turned;
  useEffect(() => tell.current?.(page), [page]);

  useEffect(() => {
    let current = true;
    // without it the panel only lacks the reference
    if (source.server === "core") lookUp().then((found) => { if (current) { setAbout(found); if (found.paged) setTotal((known) => known ?? found.total_pages); } }, () => {});
    return () => { current = false; };
  }, [source, lookUp]);

  const goTo = useRef<GoTo | null>(null);
  const shownPage = useRef(page); // for a change of the view
  shownPage.current = page;
  const [reach, setReach] = useState(1); // the last page that is known to exist, without a total
  const texts = useRef(new Map<number, Promise<api.TextPage>>());
  const begin = useCallback((start: number) => setContent((old) => ({
    kind: "pages", view: asPdf ? "pdf" : "text", start, key: old.kind === "pages" ? old.key + 1 : 0,
  })), [asPdf]);

  useEffect(() => { // a document without pages, or one whose page has to be found first
    if (page !== null) return;
    let current = true; // answers that arrive after the user moved on are dropped
    const put = (next: Content) => { if (current) setContent(next); };
    if (whole !== null) return put({ kind: "whole", box: render(clean(whole, 1), figures(null)) });
    if (source.server !== "core") return put({ kind: "elsewhere", why: "The page in the document is not known." });
    put({ kind: "loading" });
    lookUp().then((found) => {
      if (!current) return;
      setAddress((known) => known || (found.url ?? undefined));
      if (found.paged) {
        setTotal(found.total_pages);
        setLost(true);
        setPage(1);
      } else if (found.text === null) put({ kind: "elsewhere", why: "The full text cannot be shown here." });
      else setWhole(found.text);
    }, (error: unknown) => put({ kind: "elsewhere", why: reason(error) }));
    return () => { current = false; };
  }, [page, whole, source, lookUp, figures]);

  const paged = page !== null;
  useEffect(() => { if (paged) begin(shownPage.current ?? 1); }, [paged, begin]);

  const load = async (at: number): Promise<Sheet> => {
    const start = content.kind === "pages" && at === content.start;
    try {
      if (asPdf) {
        const doc = await openPdf(pdf);
        setTotal(doc.numPages);
        return { node: await pdfPage(doc, at, box.current?.clientWidth ?? 0) };
      }
      const asked = texts.current.get(at) ?? api.page(source.collection, source.doc_id, at);
      texts.current.set(at, asked);
      const { text, lines: [from] } = await asked;
      if (text === null) {
        if (start) setContent({ kind: "elsewhere", why: "The full text cannot be shown here." });
        return note("The text of this page cannot be shown here.");
      }
      setReach((old) => Math.max(old, at + 1));
      const node = render(clean(text, from), figures(at));
      const cites = first !== null && last !== null && at >= first && at <= last;
      return { node, from, mark: cites ? light(node, source, sentence, from) : null };
    } catch (error) {
      texts.current.delete(at);
      const none = error instanceof api.CallError && error.code === "no_page";
      if (none && total === null && at > (last ?? 1)) {
        setTotal(at - 1);
        setPage((old) => Math.min(old ?? 1, at - 1));
        if (start) begin(at - 1);
      } else if (start && !none) setContent({ kind: "elsewhere", why: asPdf ? "The PDF cannot be shown here." : reason(error) });
      return note(none ? "There is no text for this page." : "This page cannot be shown.");
    }
  };

  const [beside, setBeside] = useState<"contents" | "abstract" | null>(null);
  const sections = about?.sections ?? [];
  const abstract = sections.find((s) => ABSTRACT.test(s.title));
  const summary = useMemo(() => [render(about?.abstract ?? "")], [about]);
  const toSection = ({ page: to, line }: api.Section) => {
    if (window.matchMedia(NARROW).matches) setBeside(null); // there it covers the text
    if (content.kind === "whole") atLine(content.box, 1, line)?.scrollIntoView({ block: "start" });
    else if (to !== null) go(to, asPdf ? undefined : line);
  };
  const toAbstract = () => {
    if (abstract) toSection(abstract);
    else setBeside((old) => (old === "abstract" ? null : "abstract"));
  };
  const placed = content.kind === "whole" || content.kind === "pages";

  const go = (to: number, line?: number) => {
    setPage(to);
    setReach((old) => Math.max(old, to));
    if (content.kind === "pages" && to <= count) goTo.current?.(to, line);
    else begin(to);
  };
  const count = total ?? Math.max(reach, last ?? 1, page ?? 1);

  useLayoutEffect(() => {
    const at = box.current;
    if (!at || content.kind !== "whole") return;
    at.append(content.box);
    at.scrollTop = 0;
    light(content.box, source, sentence, 1)?.scrollIntoView({ block: "center" });
    return () => content.box.remove();
  }, [content, source, sentence]);

  const choose = (name: "text" | "pdf") => {
    setView(name);
    try { localStorage.setItem(VIEW, name); } catch { /* not allowed */ }
  };
  const cited = page !== null && first !== null && last !== null && page >= first && page <= last;
  const where = [lost ? "The cited page is not known" : "", cited ? source.heading_path?.at(-1) : "", version(source)].filter(Boolean).join(", ");
  const url = webUrl({ ...source, url: address });
  const reference = about?.reference;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(reference?.bibtex ?? "");
      say("Copied as BibTeX.");
    } catch { say("The browser did not allow copying."); }
  };

  const Box = close ? "aside" : "section";
  return (
    <Box className="side" aria-label={close ? "Source" : "Paper"} hidden={hidden}>
      <div className="top">
        <div>
          <Title as="h2" text={source.title || source.doc_id} />
          {close && <button type="button" className="close" aria-label="Close source" onClick={close}>✕</button>}
        </div>
        {reference && (
          <p className="reference">
            <span>{reference.line}</span>
            <button type="button" aria-label="Copy reference as BibTeX" title="Copy reference as BibTeX"
              onClick={copy}><CopySign /></button>
          </p>
        )}
        <p className="doc-place">{where}</p>
      </div>
      <div className="bar">
        <div className="tabs" role="tablist">
          <button type="button" role="tab" className="tab-text" aria-controls={id} aria-selected={!asPdf}
            onClick={() => choose("text")}>Text</button>
          <button type="button" role="tab" className="tab-pdf" aria-controls={id} aria-selected={asPdf}
            disabled={!pdf || page === null}
            title={pdf ? undefined : "This source has no PDF that can be shown here"} onClick={() => choose("pdf")}>PDF</button>
        </div>
        {placed && (sections.length >= FEW || abstract || about?.abstract) && (
          <div className="finds">
            {sections.length >= FEW && <button type="button" className="to-contents" aria-expanded={beside === "contents"}
              onClick={() => setBeside((old) => (old === "contents" ? null : "contents"))}>Contents</button>}
            {(abstract || about?.abstract) && <button type="button" className="to-abstract"
              aria-expanded={abstract ? undefined : beside === "abstract"} onClick={toAbstract}>Abstract</button>}
          </div>
        )}
        {reference?.publisher && (
          <a className="publisher" target="_blank" rel="noopener noreferrer" href={reference.publisher}>Publisher ↗</a>
        )}
        {url && url !== reference?.publisher && (
          <a className="original" target="_blank" rel="noopener noreferrer"
            href={pdf && page ? `${url}#page=${page}` : url}>{pdf ? "Open PDF" : "Open original"} ↗</a>
        )}
        <div className="pager">
          <button type="button" className="back" aria-label="Previous page" disabled={page === null || page <= 1}
            onClick={() => page !== null && go(page - 1)}>‹</button>
          {page === null
            ? <span className="page">{whole !== null ? "Whole text" : "Page unknown"}</span>
            : <PageNumber page={page} total={total} go={go} />}
          <button type="button" className="forward" aria-label="Next page"
            disabled={page === null || (total !== null && page >= total)}
            onClick={() => page !== null && go(page + 1)}>›</button>
        </div>
      </div>
      <div className="read">
      {placed && beside && (
        <nav className="contents" aria-label={beside === "contents" ? "Contents" : "Abstract"}
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setBeside(null); } }}>
          <div><b>{beside === "contents" ? "Contents" : "Abstract"}</b>
            <button type="button" aria-label="Close" onClick={() => setBeside(null)}>✕</button></div>
          {beside === "contents" ? (
            <ul>{sections.map((s, i) => (
              <li key={i} style={{ paddingInlineStart: `${Math.min(s.depth, 4) * 14}px` }}>
                <button type="button" onClick={() => toSection(s)}><span><Title text={s.title} /></span>{s.page !== null && <i>{s.page}</i>}</button>
              </li>
            ))}</ul>
          ) : <><Nodes nodes={summary} /><p className="from">From the catalogue, not from the text of the document.</p></>}
        </nav>
      )}
      <div id={id} tabIndex={0} ref={box} onKeyDown={(e) => {
        if (content.kind !== "pages" || (e.key !== "Home" && e.key !== "End")) return;
        e.preventDefault(); // the browser would aim at the end as it is before the last pages are loaded
        go(e.key === "Home" ? 1 : count);
      }} className={asPdf && content.kind !== "elsewhere" ? "doc pdf" : "doc"}>
        {content.kind === "loading" && <p>Loading …</p>}
        {content.kind === "pages" && (
          <Pages key={`${content.view} ${content.key}`} count={count} start={content.start} load={load} turned={setPage} goTo={goTo}
            keep={content.view === "pdf" ? DRAWN : Infinity} />
        )}
        {content.kind === "elsewhere" && (
          <Elsewhere why={content.why} source={{ ...source, url: address }} page={page} settings={settings} />
        )}
      </div>
      </div>
    </Box>
  );
}

const reason = (error: unknown) => (error instanceof Error ? error.message : "The page cannot be shown.");

function note(text: string): Sheet {
  const node = document.createElement("p");
  node.className = "missing";
  node.textContent = text;
  return { node };
}

// text ----------------------------------------------------------------------------------

/** Blank out what is not text, without moving any line. */
function clean(text: string, first: number): string {
  const lines = text.split("\n");
  if (first === 1 && lines[0] === "---") lines.fill("", 0, lines.indexOf("---", 1) + 1);
  return lines.map((l) => (/^\s*<!--.*-->\s*$/.test(l) ? "" : l)).join("\n");
}

const words = (text: string) => new Set(text.toLowerCase().match(/\p{L}{4,}/gu) || []);
const numbers = (text: string) => new Set(text.match(/\d+(?:[.,]\d+)+|\d{2,}/g) || []);
const common = (a: Set<string>, b: Set<string>) => [...a].filter((x) => b.has(x)).length;

/** Mark the paragraph or table row that most likely holds what was cited, if one stands out. */
function light(box: HTMLElement, source: Source, sentence: string, from: number): HTMLElement | null {
  if (!sentence || !source.lines) return null;
  const [start, end] = source.lines;
  const w = words(sentence), n = numbers(sentence);
  const score = (e: Element) => {
    const text = e.textContent ?? "";
    return 3 * common(n, numbers(text)) + common(w, words(text)) / Math.sqrt(1 + words(text).size / 40);
  };
  let best: HTMLElement | null = null, most = 2.5;
  for (const block of box.querySelectorAll<HTMLElement>("[data-lines]")) {
    const [a = 0, b = 0] = (block.dataset.lines ?? "").split("-").map(Number);
    if (from + b - 1 < start || from + a > end || /^H\d$/.test(block.tagName)) continue;
    for (const part of block.tagName === "TABLE" ? block.querySelectorAll<HTMLElement>("tbody tr") : [block]) {
      const s = score(part);
      if (s > most) [best, most] = [part, s];
    }
  }
  best?.classList.add("lit");
  return best;
}

// PDF -----------------------------------------------------------------------------------

const files = new Map<string, Promise<PDFDocumentProxy>>(); // turning pages and changing tabs keep the files
const FILES = 4;

async function openPdf(url: string): Promise<PDFDocumentProxy> {
  const known = files.get(url);
  const doc = known ?? loadPdf(url);
  files.delete(url);
  files.set(url, doc); // now the last that would go
  for (const [old, file] of files) {
    if (files.size <= FILES) break;
    files.delete(old);
    file.then((f) => f.loadingTask.destroy()).catch(() => {});
  }
  doc.catch(() => { if (files.get(url) === doc) files.delete(url); }); // to be tried again
  return doc;
}

async function loadPdf(url: string): Promise<PDFDocumentProxy> {
  const lib = await import("pdfjs-dist");
  lib.GlobalWorkerOptions.workerSrc = workerUrl;
  // Scanned pages and bitmap fonts need the image decoders. The content security policy
  // allows no WebAssembly, so PDF.js gets its JavaScript versions of them.
  const decoders = { useWasm: false, wasmUrl: `${import.meta.env.BASE_URL}wasm/` };
  return lib.getDocument({ url, enableXfa: false, ...decoders }).promise;
}

async function pdfPage(doc: PDFDocumentProxy, number: number, room: number): Promise<HTMLCanvasElement> {
  const page = await doc.getPage(number);
  const width = Math.min(Math.max(room - 32, 280), 1000);
  const scale = width / page.getViewport({ scale: 1 }).width;
  const dense = Math.min(window.devicePixelRatio || 1, 2);
  const viewport = page.getViewport({ scale: scale * dense });
  const canvas = document.createElement("canvas");
  canvas.width = viewport.width;
  canvas.height = viewport.height;
  canvas.style.width = `${width}px`;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", `Page ${number} of the PDF`);
  await page.render({ canvas, viewport }).promise;
  return canvas;
}

// ways to get it ------------------------------------------------------------------------

function Elsewhere({ why, source, page, settings }: {
  why: string; source: Source; page: number | null; settings: Session;
}) {
  const url = webUrl(source);
  const section = source.heading_path?.at(-1);
  const look = page ? ` Look for page ${page}${section ? `, section “${section}”` : ""}.` : "";
  const library = settings.open_rights.includes(source.rights ?? "") ? [] : settings.library_access;
  return (
    <div className="no">
      <strong>{why}</strong>
      {url && <>
        <p>You may have access at the source.{look}</p>
        <Way href={url} label="Open at the source ↗" hint="Uses the access of your own institute" />
        {library.map(({ label, template, hint }) => (
          <Way key={label} href={template.replace("{url}", () => url)} label={`${label} ↗`} hint={hint} />
        ))}
      </>}
    </div>
  );
}

const Way = ({ href, label, hint }: { href: string; label: string; hint?: string | undefined }) => (
  <a href={href} target="_blank" rel="noopener noreferrer"><b>{label}</b>{hint && <span>{hint}</span>}</a>
);
