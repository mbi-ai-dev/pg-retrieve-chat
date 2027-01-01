// The source panel (docs/spec.md 3.1): a page as text or as PDF, or the ways to get it.
import * as api from "./api.js";
import { render, renderTitle } from "./render.js";

const $ = (id) => document.getElementById(id);
const VIEW = "pg-retrieve-chat.view";

let settings = { pdf_sites: [], library_access: [], open_rights: [] };
let shown = null; // {source, sentence, page, first, last, total}
let view = "text";
let turn = 0; // answers that arrive after the user moved on are dropped
let pdf = null; // {url, doc}

try { view = localStorage.getItem(VIEW) === "pdf" ? "pdf" : "text"; } catch { /* not allowed */ }

export function setup(session) {
  settings = session;
  $("tab-text").onclick = () => choose("text");
  $("tab-pdf").onclick = () => choose("pdf");
  $("back").onclick = () => turnTo(shown.page - 1);
  $("forward").onclick = () => turnTo(shown.page + 1);
}

export const isOpen = () => shown !== null;
const pdfUrl = (s) => (settings.pdf_sites.some((site) => s.url?.startsWith(site)) ? s.url : null);
const webUrl = (s) => (/^https?:\/\//.test(s.url || "") ? s.url : null);

/** Show a source; `sentence` is the text it was cited for. */
export function open(source, sentence) {
  const [first, last] = source.pages || [null, null];
  shown = { source, sentence, page: first, first, last, total: null };
  $("side").hidden = false;
  draw();
}

export function close() {
  shown = null;
  turn++;
  $("side").hidden = true;
}

function choose(name) {
  view = name;
  try { localStorage.setItem(VIEW, name); } catch { /* not allowed */ }
  draw();
}

function turnTo(page) {
  shown.page = page;
  draw();
}

function head(place) {
  const { source, page, total } = shown;
  $("doc-title").replaceChildren(...renderTitle(source.title || source.doc_id));
  $("doc-place").textContent = [place, source.version && version(source)].filter(Boolean).join(", ");
  $("page").textContent = page ? `PDF page ${page}${total ? ` of ${total}` : ""}` : "Page unknown";
  $("back").disabled = !page || page <= 1;
  $("forward").disabled = !page || (total !== null && page >= total);
  const url = webUrl(source);
  $("original").hidden = !url;
  if (url) $("original").href = pdfUrl(source) && page ? `${url}#page=${page}` : url;
  const asPdf = view === "pdf" && pdfUrl(source) && page;
  $("tab-pdf").disabled = !pdfUrl(source) || !page;
  $("tab-text").setAttribute("aria-selected", String(!asPdf));
  $("tab-pdf").setAttribute("aria-selected", String(Boolean(asPdf)));
  $("doc").className = asPdf ? "pdf" : "";
  return asPdf;
}

const version = (s) => (/\/pdf\/.*v(\d+)$/.exec(s.url || "") ? `version ${RegExp.$1}` : "");

async function draw() {
  const mine = ++turn;
  const { source, page } = shown;
  const place = page >= shown.first && page <= shown.last ? (source.heading_path || []).at(-1) : "";
  const box = $("doc");
  const asPdf = head(place);
  box.replaceChildren(note("Loading …"));
  try {
    const content = asPdf ? await pdfPage(source, page, box) : await textPage(source, page);
    if (mine !== turn) return;
    box.replaceChildren(...content);
    box.scrollTop = 0;
    if (!asPdf) light(box);
  } catch (error) {
    if (mine !== turn) return;
    if (error.code === "no_page" && page > shown.last) {
      shown.total = page - 1;
      return turnTo(page - 1);
    }
    const what = asPdf ? "The PDF cannot be shown here." : error.message;
    box.className = "";
    box.replaceChildren(elsewhere(what));
  }
  if (mine === turn) head(place);
}

// text ----------------------------------------------------------------------------------

async function textPage(source, page) {
  if (!page) return [elsewhere("The page in the document is not known.")];
  const found = await api.page(source.collection, source.doc_id, page);
  if (found.text === null) return [elsewhere("The full text cannot be shown here.")];
  shown.from = found.lines[0];
  return [render(clean(found.text, found.lines[0]))];
}

/** Blank out what is not text, without moving any line. */
function clean(text, first) {
  const lines = text.split("\n");
  if (first === 1 && lines[0] === "---") {
    const end = lines.indexOf("---", 1);
    for (let i = 0; i <= end; i++) lines[i] = "";
  }
  return lines.map((l) => (/^\s*<!--.*-->\s*$/.test(l) ? "" : l)).join("\n");
}

const words = (text) => new Set(text.toLowerCase().match(/\p{L}{4,}/gu) || []);
const numbers = (text) => new Set(text.match(/\d+(?:[.,]\d+)+|\d{2,}/g) || []);
const common = (a, b) => [...a].filter((x) => b.has(x)).length;

/** Mark the paragraph or table row that most likely holds what was cited, if one stands out. */
function light(box) {
  const { source, sentence, from } = shown;
  if (!sentence || !source.lines) return;
  const [w, n] = [words(sentence), numbers(sentence)];
  const score = (e) => {
    const text = e.textContent;
    return 3 * common(n, numbers(text)) + common(w, words(text)) / Math.sqrt(1 + words(text).size / 40);
  };
  let best = null, most = 2.5;
  for (const block of box.querySelectorAll("[data-lines]")) {
    const [a, b] = block.dataset.lines.split("-").map(Number);
    if (from + b - 1 < source.lines[0] || from + a > source.lines[1] || /^H\d$/.test(block.tagName)) continue;
    for (const part of block.tagName === "TABLE" ? block.querySelectorAll("tbody tr") : [block]) {
      const s = score(part);
      if (s > most) [best, most] = [part, s];
    }
  }
  if (!best) return;
  best.classList.add("lit");
  best.scrollIntoView({ block: "center" });
}

// PDF -----------------------------------------------------------------------------------

async function pdfPage(source, number, box) {
  const lib = await import("../vendor/pdf.min.mjs");
  lib.GlobalWorkerOptions.workerSrc = "/static/vendor/pdf.worker.min.mjs";
  const url = pdfUrl(source);
  if (pdf?.url !== url) {
    pdf?.doc.destroy?.();
    pdf = null;
    // Scanned pages and bitmap fonts need the image decoders. The content security policy
    // allows no WebAssembly, so PDF.js gets its JavaScript versions of them.
    const decoders = { useWasm: false, wasmUrl: "/static/vendor/wasm/" };
    const doc = await lib.getDocument({
      url, isEvalSupported: false, enableXfa: false, ...decoders,
    }).promise;
    pdf = { url, doc };
  }
  shown.total = pdf.doc.numPages;
  const page = await pdf.doc.getPage(number);
  const width = Math.max(box.clientWidth - 32, 280);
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
  return [canvas];
}

// ways to get it ------------------------------------------------------------------------

function note(text) {
  const p = document.createElement("p");
  p.textContent = text;
  return p;
}

function elsewhere(why) {
  const { source, page } = shown;
  const box = document.createElement("div");
  box.className = "no";
  const strong = document.createElement("strong");
  strong.textContent = why;
  box.append(strong);
  const url = webUrl(source);
  if (!url) return box;
  const section = (source.heading_path || []).at(-1);
  box.append(note("You may have access at the source." + (page ? ` Look for page ${page}` +
    `${section ? `, section “${section}”` : ""}.` : "")));
  box.append(way(url, "Open at the source ↗", "Uses the access of your own institute"));
  if (!settings.open_rights.includes(source.rights))
    for (const { label, template, hint } of settings.library_access)
      box.append(way(template.replace("{url}", () => url), `${label} ↗`, hint));
  return box;
}

function way(href, label, hint) {
  const a = document.createElement("a");
  Object.assign(a, { href, target: "_blank", rel: "noopener noreferrer" });
  const b = document.createElement("b");
  b.textContent = label;
  a.append(b);
  if (hint) a.append(Object.assign(document.createElement("span"), { textContent: hint }));
  return a;
}
