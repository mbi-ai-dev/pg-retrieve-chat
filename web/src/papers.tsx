// The Papers tab: collections as folders, and the documents in them (docs/spec.md 3.3).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Title } from "./answer";
import * as api from "./api";
import type { Collection, Filter, Listed } from "./api";
import { papersHash, type PapersPlace } from "./place";
import { Tree, type Node } from "./tree";

export interface Folder { name: string; path: string; documents: number; children: Folder[] }

const ALL: Folder = { name: "All papers", path: "", documents: 0, children: [] };

/** The names of the collections are paths; each step of them is a folder. */
function tree(collections: Collection[]): Folder {
  const root: Folder = { ...ALL, children: [] };
  for (const { name, documents } of [...collections].sort((a, b) => a.name.localeCompare(b.name))) {
    let at = root;
    at.documents += documents;
    for (const step of name.split("/")) {
      const path = at.path ? `${at.path}/${step}` : step;
      let next = at.children.find((f) => f.path === path);
      if (!next) at.children.push((next = { name: step, path, documents: 0, children: [] }));
      next.documents += documents;
      at = next;
    }
  }
  return root;
}

const within = (path: string, folder: string) => !folder || `${path}/`.startsWith(`${folder}/`);

/** The collections, loaded when the tab is first opened. */
export function useCollections(active: boolean) {
  const [collections, setCollections] = useState<Collection[] | null>(null);
  const asked = useRef(false);
  useEffect(() => {
    if (!active || asked.current) return;
    asked.current = true;
    api.collections().then(setCollections, (error: unknown) => {
      asked.current = false; // again when the tab is opened the next time
      throw error; // said by the page, like other calls
    });
  }, [active]);
  return useMemo(() => collections && { collections, root: tree(collections) }, [collections]);
}

// left side -----------------------------------------------------------------------------------

export function Folders({ root, place, chosen }: { root: Folder; place: PapersPlace; chosen: () => void }) {
  const node = (f: Folder): Node => ({ key: f.path, name: f.name, count: f.documents, children: f.children.map(node) });
  return <Tree nodes={[node(root)]} here={place.folder} above={(path) => within(place.folder, path)}
    href={(folder) => papersHash({ ...place, folder })} chosen={chosen} />;
}

// right side ----------------------------------------------------------------------------------

interface Found { documents: Listed[]; next: string | null }

export function Papers({ root, collections, filters, place, open, current }: {
  root: Folder; collections: Collection[]; filters: Filter[]; place: PapersPlace;
  open: (document: Listed) => void; current: string | null;
}) {
  const { folder, wanted } = place;
  const steps = folder ? folder.split("/") : [];
  let here: Folder | undefined = root;
  for (const step of steps) here = here?.children.find((f) => f.name === step);
  const inside = useMemo(() => collections.filter((c) => within(c.name, folder)), [collections, folder]);
  return (
    <div className="wrap papers">
      <nav className="path" aria-label="Folder">
        {["", ...steps].map((step, i) => {
          const path = steps.slice(0, i).join("/");
          const name = i ? step : ALL.name;
          return i === steps.length
            ? <h2 key={path}>{name}</h2>
            : <span key={path}><a href={papersHash({ folder: path, wanted })}>{name}</a> › </span>;
        })}
      </nav>
      {here && here.children.length > 0 && (
        <ul className="inner">
          {here.children.map((f) => (
            <li key={f.path}><a href={papersHash({ folder: f.path, wanted })}><span>{f.name}/</span> <small>{f.documents}</small></a></li>
          ))}
        </ul>
      )}
      <Documents within={folder ? { folder } : {}} collections={inside} filters={filters} wanted={wanted}
        address={(wanted) => papersHash({ folder, wanted })} open={open} current={current} />
    </div>
  );
}

/** The documents of a folder or of a topic, with filters and order. */
export function Documents({ within, collections, filters, wanted, address, open, current }: {
  within: { folder?: string; topic?: string }; collections: Collection[]; filters: Filter[];
  wanted: Record<string, string>; address: (wanted: Record<string, string>) => string;
  open: (document: Listed) => void; current: string | null;
}) {
  const place = JSON.stringify(within);
  const key = JSON.stringify([within, Object.entries(wanted).filter(([, v]) => v)]);
  const [found, setFound] = useState<{ key: string; place: string; result: Found | string } | null>(null);
  const [busy, setBusy] = useState(false);
  const now = useRef(key);
  now.current = key;

  const load = useCallback(async (cursor?: string) => {
    setBusy(true);
    try {
      const used = Object.fromEntries(Object.entries(wanted).filter(([, v]) => v));
      const got = await api.documents({ ...used, ...within, ...(cursor && { cursor }) });
      if (now.current !== key) return; // the user moved on
      setFound((old) => {
        const before = cursor && old && typeof old.result !== "string" ? old.result.documents : [];
        return { key, place, result: { documents: [...before, ...got.documents], next: got.next } };
      });
    } catch (error) {
      if (now.current !== key) return;
      if (!(error instanceof api.CallError) || error.code === "signed_out" || cursor) throw error;
      setFound({ key, place, result: error.message });
    } finally {
      if (now.current === key) setBusy(false);
    }
  }, [key]); // the place and the filters are in the key

  useEffect(() => void load(), [load]);

  const fields = useMemo(() => {
    const types: Record<string, string> = {};
    for (const c of collections) Object.assign(types, c.fields);
    return types;
  }, [collections]);
  const change = (next: Record<string, string>) => location.replace(address({ ...wanted, ...next }));
  const usable = filters.filter((f) => fields[f.field]);
  const result = found?.place === place ? found.result : null; // the old list stays until the filter is done
  const narrowed = Object.keys(wanted).some((name) => name !== "sort" && wanted[name]);

  return (
    <>
      <form className="filters" onSubmit={(e) => e.preventDefault()}>
        {fields.title && <Field label="Words in the title" value={wanted.title} change={(title) => change({ title })} />}
        {usable.map((f) => <FilterField key={f.field} filter={f} type={fields[f.field]!} wanted={wanted} change={change} />)}
        <label>Order
          <select value={wanted.sort ?? ""} onChange={(e) => change({ sort: e.target.value })}>
            <option value="">Title</option>
            {usable.filter((f) => ["int", "date", "keyword"].includes(fields[f.field]!)).flatMap((f) => {
              const ranged = fields[f.field] !== "keyword";
              return ranged
                ? [<option key={`-${f.field}`} value={`-${f.field}`}>{f.label}, newest first</option>,
                  <option key={f.field} value={f.field}>{f.label}, oldest first</option>]
                : [<option key={f.field} value={f.field}>{f.label}</option>];
            })}
          </select>
        </label>
      </form>
      {narrowed && <Active wanted={wanted} filters={filters} change={change} />}
      {typeof result === "string" && <p className="failed">{result}</p>}
      {!result && <p>Loading …</p>}
      {result && typeof result !== "string" && (
        <>
          {!result.documents.length && (
            <p>{narrowed
              ? "Nothing found. The filters look only at titles and details; to find something by its content, ask in the chat."
              : "There are no papers here."}</p>
          )}
          <ul className="docs" aria-busy={found?.key !== key}>
            {result.documents.map((d) => {
              const id = `${d.collection}/${d.doc_id}`;
              return (
                <li key={id}>
                  <button type="button" className={id === current ? "on" : ""} onClick={() => open(d)}>
                    <b><Title text={d.title || d.doc_id} /></b>
                    {d.summary && <span>{d.summary}</span>}
                    <small>{[...details(d), d.collection === within.folder ? "" : d.collection].filter(Boolean).join(" · ")}</small>
                  </button>
                </li>
              );
            })}
          </ul>
          {result.next && (
            <button type="button" className="act" disabled={busy || found?.key !== key} onClick={() => void load(result.next ?? undefined)}>Show more</button>
          )}
        </>
      )}
    </>
  );
}

const details = (d: Listed) => Object.values(d.fields ?? {}).flat().filter((v) => v !== null && v !== "").map(String);

/** A text field that takes effect shortly after typing. */
export function Field({ label, value = "", change, type = "search" }: {
  label: string; value?: string | undefined; change: (value: string) => void; type?: string;
}) {
  const [typed, setTyped] = useState(value);
  const sent = useRef(value);
  const latest = useRef(change);
  latest.current = change;
  useEffect(() => { // changed elsewhere: by the back button, or a filter that was removed
    if (value !== sent.current) setTyped(value);
    sent.current = value;
  }, [value]);
  useEffect(() => {
    const clean = typed.trim();
    if (clean === sent.current) return;
    const timer = setTimeout(() => { sent.current = clean; latest.current(clean); }, 350);
    return () => clearTimeout(timer);
  }, [typed]);
  return (
    <label>{label}<input type={type} value={typed} maxLength={200} onChange={(e) => setTyped(e.target.value)} /></label>
  );
}

function FilterField({ filter: { field, label, values }, type, wanted, change }: {
  filter: Filter; type: string; wanted: Record<string, string>; change: (next: Record<string, string>) => void;
}) {
  if (type === "int" || type === "date") {
    const input = type === "int" ? "number" : "date";
    return (
      <>
        <Field label={`${label} from`} type={input} value={wanted[`${field}.from`]} change={(v) => change({ [`${field}.from`]: v })} />
        <Field label="to" type={input} value={wanted[`${field}.to`]} change={(v) => change({ [`${field}.to`]: v })} />
      </>
    );
  }
  if (!values.length) return <Field label={label} value={wanted[field]} change={(v) => change({ [field]: v })} />;
  return (
    <label>{label}
      <select value={wanted[field] ?? ""} onChange={(e) => change({ [field]: e.target.value })}>
        <option value="">Any</option>
        {values.map((v) => <option key={v}>{v}</option>)}
      </select>
    </label>
  );
}

/** The filters in use, each with a way to remove it, also where the folder has no field for it. */
function Active({ wanted, filters, change }: {
  wanted: Record<string, string>; filters: Filter[]; change: (next: Record<string, string>) => void;
}) {
  const label = (name: string) => {
    const [field = "", end] = name.split(".");
    const known = field === "title" ? "Title" : filters.find((f) => f.field === field)?.label ?? field;
    return end ? `${known} ${end}` : known;
  };
  return (
    <p className="active">
      {Object.entries(wanted).filter(([name, value]) => name !== "sort" && value).map(([name, value]) => (
        <button type="button" key={name} aria-label={`Remove filter ${label(name)}: ${value}`}
          onClick={() => change({ [name]: "" })}>{label(name)}: {value} ✕</button>
      ))}
    </p>
  );
}
