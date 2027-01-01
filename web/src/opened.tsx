// The papers that were opened, each in a tab of its own (docs/spec.md 3, "Papers in tabs").
import { useEffect, useRef, useState } from "react";
import { Title } from "./answer";
import * as api from "./api";
import type { Session } from "./api";
import { paperHash, paperPlace, type PaperPlace } from "./place";
import { SourcePanel, type Shown } from "./source";

const KEPT = "pg-retrieve-chat.opened";

export const keyOf = ({ collection, doc_id }: PaperPlace) => `${collection}/${doc_id}`;

/** The addresses of the open papers, as they were before the page was loaded again. */
export function restored(): string[] {
  try {
    const found: unknown = JSON.parse(sessionStorage.getItem(KEPT) ?? "[]");
    return Array.isArray(found) ? found.filter((h): h is string => typeof h === "string" && paperPlace(h) !== null) : [];
  } catch { return []; }
}

export function keep(opened: string[] | null) {
  try {
    if (opened?.length) sessionStorage.setItem(KEPT, JSON.stringify(opened));
    else sessionStorage.removeItem(KEPT);
  } catch { /* not allowed */ }
}

/** The open papers with the one at this address, which takes the place of an older address of the same paper. */
export function withPaper(opened: string[], hash: string): string[] {
  const place = paperPlace(hash);
  if (!place || opened.includes(hash)) return opened;
  const at = opened.findIndex((h) => keyOf(paperPlace(h)!) === keyOf(place));
  return at < 0 ? [...opened, hash] : opened.with(at, hash);
}

export function PaperTabs({ opened, current, names, close }: {
  opened: string[]; current: string | null; names: Record<string, string>; close: (hash: string) => void;
}) {
  const here = useRef<HTMLLIElement>(null);
  useEffect(() => { here.current?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [current, opened.length]);
  return (
    <ul id="opened" aria-label="Open papers">
      {opened.map((hash) => {
        const place = paperPlace(hash)!, key = keyOf(place), name = names[key] ?? place.doc_id;
        return (
          <li key={key} className={key === current ? "on" : ""} ref={key === current ? here : null}
            onAuxClick={(e) => { if (e.button === 1) { e.preventDefault(); close(hash); } }}>
            <a href={hash} title={name} aria-current={key === current ? "page" : undefined}><Title text={name} /></a>
            <button type="button" aria-label={`Close ${name}`} title="Close" onClick={() => close(hash)}>✕</button>
          </li>
        );
      })}
    </ul>
  );
}

/** One paper over the whole page. It stays as it is while another tab is shown. */
export function Paper({ hash, settings, say, hidden, named }: {
  hash: string; settings: Session; say: (text: string) => void; hidden: boolean; named: (key: string, name: string) => void;
}) {
  const place = paperPlace(hash)!;
  const { collection, doc_id } = place;
  const [found, setFound] = useState<api.About | string | null>(null);
  const [seen, setSeen] = useState(!hidden); // nothing is drawn before the tab is first shown
  const at = useRef(place.page); // the page that is shown
  const [start, setStart] = useState({ page: place.page, key: 0 });
  useEffect(() => { if (!hidden) setSeen(true); }, [hidden]);

  useEffect(() => {
    let current = true;
    api.about(collection, doc_id).then((about) => {
      if (!current) return;
      setFound(about);
      named(`${collection}/${doc_id}`, about.title || doc_id);
    }, (error: unknown) => {
      if (!(error instanceof api.CallError) || error.code === "signed_out") throw error; // said by the page
      if (current) setFound(error.message);
    });
    return () => { current = false; };
  }, [collection, doc_id, named]);

  useEffect(() => { // another page of it was asked for, by a link or the back button
    if (place.page === at.current) return;
    at.current = place.page;
    setStart((old) => ({ page: place.page, key: old.key + 1 }));
  }, [place.page]);

  const turned = (page: number | null) => {
    const next = page ?? 1;
    if (next === at.current) return;
    at.current = next;
    const mine = paperPlace(location.hash);
    if (mine && keyOf(mine) === keyOf(place)) location.replace(paperHash({ collection, doc_id, page: next }));
  };

  if (!found || typeof found === "string" || !seen)
    return <div className="doc" hidden={hidden}><p className={found ? "failed" : ""}>{typeof found === "string" ? found : "Loading …"}</p></div>;
  const shown: Shown = {
    sentence: "", total: found.total_pages, whole: found.text, about: found,
    source: {
      collection, doc_id, server: "core", title: found.title || doc_id, pages: found.paged ? [start.page, start.page] : null,
      ...(found.url && { url: found.url }), ...(found.version && { version: found.version }),
      ...(found.rights && { rights: found.rights }),
    },
  };
  return <Panel key={start.key} shown={shown} settings={settings} say={say} hidden={hidden} turned={turned} />;
}

/** Keeps the first `shown`, since a new object would open the paper anew. */
function Panel({ shown, ...rest }: {
  shown: Shown; settings: Session; say: (text: string) => void; hidden: boolean; turned: (page: number | null) => void;
}) {
  const [first] = useState(shown);
  return <SourcePanel shown={first} {...rest} />;
}
