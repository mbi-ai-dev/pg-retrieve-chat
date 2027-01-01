// Where the user is, in the part of the address after the "#" (docs/spec.md 3).
import { useSyncExternalStore } from "react";

export type Tab = "chat" | "papers" | "topics" | "graph" | "paper";

/** What the Papers tab shows: a folder ("" is all) and the filters, order included. */
export interface PapersPlace { folder: string; wanted: Record<string, string> }

const subscribe = (changed: () => void) => {
  addEventListener("hashchange", changed);
  return () => removeEventListener("hashchange", changed);
};
export const useHash = () => useSyncExternalStore(subscribe, () => location.hash);

export const tabOf = (hash: string, topics: boolean): Tab => {
  const name = /^#\/(papers|topics|graph)(?:[/?]|$)/.exec(hash)?.[1];
  if (paperPlace(hash)) return "paper";
  return name === "papers" || ((name === "topics" || name === "graph") && topics) ? name : "chat";
};

export function papersPlace(hash: string): PapersPlace {
  const [path = "", query = ""] = hash.replace(/^#\/papers\/?/, "").split(/\?(.*)/s);
  let folder = "";
  try { folder = path.split("/").filter(Boolean).map(decodeURIComponent).join("/"); } catch { /* not ours */ }
  return { folder, wanted: Object.fromEntries(new URLSearchParams(query)) };
}

export function papersHash({ folder, wanted }: PapersPlace): string {
  const path = folder ? `/${folder.split("/").map(encodeURIComponent).join("/")}` : "";
  const query = new URLSearchParams(Object.entries(wanted).filter(([, v]) => v)).toString();
  return `#/papers${path}${query && `?${query}`}`;
}

/** A paper in a tab of its own, and the page of it. */
export interface PaperPlace { collection: string; doc_id: string; page: number }

export function paperPlace(hash: string): PaperPlace | null {
  const [, path, page] = /^#\/paper\/([^?]+)(?:\?page=(\d{1,6}))?$/.exec(hash) ?? [];
  if (!path) return null;
  try {
    const steps = path.split("/").map(decodeURIComponent), doc_id = steps.pop();
    return doc_id && steps.length && steps.every(Boolean)
      ? { collection: steps.join("/"), doc_id, page: Math.max(Number(page ?? 1), 1) } : null;
  } catch { return null; }
}

export const paperHash = ({ collection, doc_id, page = 1 }: { collection: string; doc_id: string; page?: number }) =>
  `#/paper/${[...collection.split("/"), doc_id].map(encodeURIComponent).join("/")}${page > 1 ? `?page=${page}` : ""}`;

/** What the Topics and the Graph tab show: a topic ("" is all), the search, and the filters of its papers. */
export interface TopicsPlace { topic: string; graph: boolean; find: string; wanted: Record<string, string> }

export function topicsPlace(hash: string): TopicsPlace {
  const [path = "", query = ""] = hash.replace(/^#\/(topics|graph)\/?/, "").split(/\?(.*)/s);
  let topic = "";
  try { topic = decodeURIComponent(path); } catch { /* not ours */ }
  const { find = "", ...wanted } = Object.fromEntries(new URLSearchParams(query));
  return { topic, graph: hash.startsWith("#/graph"), find, wanted };
}

export function topicsHash({ topic, graph, find, wanted }: TopicsPlace): string {
  const query = new URLSearchParams([
    ...(find ? [["find", find]] : []),
    ...Object.entries(wanted).filter(([, v]) => v),
  ]).toString();
  return `#/${graph ? "graph" : "topics"}${topic && `/${encodeURIComponent(topic)}`}${query && `?${query}`}`;
}
