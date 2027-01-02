// The pages of a document below each other (docs/spec.md 3.1). Only those near the screen are loaded.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

/** What a page shows; `mark` is the place in it to begin with, if there is one, and `from` its first line. */
export interface Sheet { node: HTMLElement; mark?: HTMLElement | null; from?: number }
export type GoTo = (page: number, line?: number) => void;

/** The element of a text that begins at this line of the document, or the last one before it. */
export function atLine(node: HTMLElement, from: number, line: number): HTMLElement | null {
  const parts = [...node.querySelectorAll<HTMLElement>("[data-lines]")];
  return parts.findLast((part) => from + Number.parseInt(part.dataset.lines ?? "", 10) <= line) ?? null;
}

const sizeOf = (view: HTMLElement) => `${view.scrollHeight} ${view.clientHeight} ${view.clientWidth}`;
const WAIT = 80; // ms; pages that only rush past are not loaded

/**
 * `count` pages, beginning at `start`. To begin anew, give it another `key`.
 * `keep` is the number of loaded pages to hold on to, since drawn PDF pages need much memory.
 */
export function Pages({ count, start, load, turned, goTo, keep = Infinity }: {
  count: number; start: number; load: (page: number) => Promise<Sheet>; turned: (page: number) => void;
  goTo: RefObject<GoTo | null>; keep?: number;
}) {
  const reel = useRef<HTMLDivElement>(null);
  const latest = useRef({ load, turned });
  latest.current = { load, turned };
  const near = useRef(new Set<number>()), loaded = useRef(new Set<number>());
  const from = useRef(new Map<number, number>()); // the first line of each loaded page
  const now = useRef(start);
  // Where the view stays while pages around it get their height, until the user scrolls.
  const held = useRef<{ page: number; line?: number | undefined; mark: HTMLElement | null; top: number; size: string } | null>({ page: start, mark: null, top: 0, size: "" });
  const alive = useRef(true);

  const box = () => reel.current?.parentElement as HTMLElement;
  const sheets = () => [...(reel.current?.children ?? [])] as HTMLElement[];

  const settle = useCallback(() => {
    const at = held.current, view = box();
    const sheet = at && sheets()[at.page - 1];
    if (!at || !sheet || !view.clientHeight) return;
    const { top, height } = (at.mark ?? sheet).getBoundingClientRect();
    view.scrollTop += top - view.getBoundingClientRect().top - (at.mark && at.line === undefined ? Math.max((view.clientHeight - height) / 2, 0) : 0);
    at.top = view.scrollTop;
    at.size = sizeOf(view);
  }, []);

  const show = useCallback((page: number) => {
    if (page === now.current) return;
    now.current = page;
    latest.current.turned(page);
  }, []);

  const fill = useCallback(async (page: number) => {
    const sheet = sheets()[page - 1];
    if (!sheet || loaded.current.has(page)) return;
    loaded.current.add(page);
    const { node, mark, from: first } = await latest.current.load(page);
    if (!alive.current || !loaded.current.has(page) || !sheet.isConnected) return;
    sheet.replaceChildren(node);
    sheet.style.minHeight = "";
    sheet.classList.remove("wait");
    if (first !== undefined) from.current.set(page, first);
    const at = held.current;
    if (at?.page === page) {
      at.mark = at.line === undefined ? mark ?? null : first === undefined ? null : atLine(node, first, at.line);
      settle();
    }
    const far = [...loaded.current].filter((n) => !near.current.has(n)).sort((a, b) => Math.abs(b - now.current) - Math.abs(a - now.current));
    for (const old of far.slice(0, Math.max(loaded.current.size - keep, 0))) {
      const gone = sheets()[old - 1];
      loaded.current.delete(old);
      if (!gone) continue;
      gone.style.minHeight = `${gone.offsetHeight}px`;
      gone.classList.add("wait");
      gone.replaceChildren();
    }
  }, [keep, settle]);

  goTo.current = (page, line) => {
    const first = loaded.current.has(page) ? from.current.get(page) : undefined, sheet = sheets()[page - 1];
    const mark = line !== undefined && first !== undefined && sheet ? atLine(sheet, first, line) : null;
    held.current = { page, line, mark, top: 0, size: "" };
    settle();
    show(page);
    void fill(page);
  };

  useLayoutEffect(() => {
    alive.current = true;
    settle();
    void fill(start);
    return () => { alive.current = false; loaded.current.clear(); near.current.clear(); };
  }, [start, settle, fill]);

  useEffect(() => { // the page in the middle of the screen is the one that is shown
    const view = box();
    let frame = 0;
    const look = () => {
      frame = 0;
      const all = sheets();
      if (!view.clientHeight || !all.length) return; // another tab is shown, or the pages are gone
      if (held.current) {
        if (held.current.size !== sizeOf(view)) return settle(); // moved by a page that got its height
        if (Math.abs(view.scrollTop - held.current.top) <= 2) return;
        held.current = null;
      }
      const middle = view.scrollTop + view.clientHeight / 2;
      const end = view.scrollTop + view.clientHeight >= view.scrollHeight - 2;
      show(end ? all.length : Math.max(all.findLastIndex((s) => s.offsetTop <= middle) + 1, 1));
    };
    const scrolled = () => { frame ||= requestAnimationFrame(look); };
    view.addEventListener("scroll", scrolled, { passive: true });
    return () => { view.removeEventListener("scroll", scrolled); cancelAnimationFrame(frame); };
  }, [show, settle]);

  useEffect(() => {
    const view = box();
    let timer = 0;
    const numberOf = (e: Element) => Number((e as HTMLElement).dataset.page);
    const loads = new IntersectionObserver((entries) => {
      for (const e of entries) near.current[e.isIntersecting ? "add" : "delete"](numberOf(e.target));
      clearTimeout(timer);
      timer = window.setTimeout(() => {
        for (const page of [...near.current].sort((a, b) => Math.abs(a - now.current) - Math.abs(b - now.current))) void fill(page);
      }, WAIT);
    }, { root: view, rootMargin: "100% 0px" });

    // Pages above the screen that get their height must not move what is being read.
    const heights = new Map<Element, number>();
    const sizes = new ResizeObserver((entries) => {
      if (!view.clientHeight) return;
      let moved = 0;
      for (const { target } of entries.sort((a, b) => numberOf(a.target) - numberOf(b.target))) {
        const sheet = target as HTMLElement, old = heights.get(sheet) ?? sheet.offsetHeight;
        heights.set(sheet, sheet.offsetHeight);
        if (sheet.offsetTop - moved + old <= view.scrollTop) moved += sheet.offsetHeight - old;
      }
      if (held.current) settle();
      else if (moved) view.scrollTop += moved;
    });
    for (const sheet of sheets()) {
      loads.observe(sheet);
      sizes.observe(sheet);
    }
    return () => { clearTimeout(timer); loads.disconnect(); sizes.disconnect(); };
  }, [count, fill, settle]);

  return (
    <div className="reel" ref={reel}>
      {Array.from({ length: count }, (_, i) => <section key={i} className="sheet wait" data-page={i + 1} aria-label={`Page ${i + 1}`} />)}
    </div>
  );
}

/** "Page 3 of 14", where the 3 can be changed. */
export function PageNumber({ page, total, go }: { page: number; total: number | null; go: GoTo }) {
  const [typed, setTyped] = useState<string | null>(null);
  const done = () => {
    const wanted = Number.parseInt(typed ?? "", 10);
    setTyped(null);
    if (wanted >= 1 && wanted !== page) go(total === null ? wanted : Math.min(wanted, total));
  };
  return (
    <form className="page" title="Page of the PDF file; the printed number can differ" onSubmit={(e) => { e.preventDefault(); done(); }}>
      <label>Page <input type="text" inputMode="numeric" autoComplete="off" maxLength={5} value={typed ?? page}
        style={{ width: `${Math.max(String(total ?? page).length, 2) + 1.5}ch` }}
        onFocus={(e) => e.currentTarget.select()} onBlur={done}
        onKeyDown={(e) => { if (e.key === "Escape" && typed !== null) { e.stopPropagation(); setTyped(null); } }}
        onChange={(e) => setTyped(e.currentTarget.value.replace(/\D/g, ""))} /></label>{total ? ` of ${total}` : ""}
    </form>
  );
}
