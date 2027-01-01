// Where the user is, in the part of the address after the "#" (docs/spec.md 3).
import { useSyncExternalStore } from "react";

export type Tab = "chat" | "papers" | "topics";

/** What the Papers tab shows: a folder ("" is all) and the filters, order included. */
export interface PapersPlace { folder: string; wanted: Record<string, string> }

const subscribe = (changed: () => void) => {
  addEventListener("hashchange", changed);
  return () => removeEventListener("hashchange", changed);
};
export const useHash = () => useSyncExternalStore(subscribe, () => location.hash);

export const tabOf = (hash: string, topics: boolean): Tab => {
  const name = /^#\/(papers|topics)(?:[/?]|$)/.exec(hash)?.[1];
  return name === "papers" || (name === "topics" && topics) ? name : "chat";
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

/** What the Topics tab shows: a topic ("" is all), as tree or graph, the search, and the filters of its papers. */
export interface TopicsPlace { topic: string; graph: boolean; find: string; wanted: Record<string, string> }

export function topicsPlace(hash: string): TopicsPlace {
  const [path = "", query = ""] = hash.replace(/^#\/topics\/?/, "").split(/\?(.*)/s);
  let topic = "";
  try { topic = decodeURIComponent(path); } catch { /* not ours */ }
  const { view, find = "", ...wanted } = Object.fromEntries(new URLSearchParams(query));
  return { topic, graph: view === "graph", find, wanted };
}

export function topicsHash({ topic, graph, find, wanted }: TopicsPlace): string {
  const query = new URLSearchParams([
    ...(graph ? [["view", "graph"]] : []), ...(find ? [["find", find]] : []),
    ...Object.entries(wanted).filter(([, v]) => v),
  ]).toString();
  return `#/topics${topic && `/${encodeURIComponent(topic)}`}${query && `?${query}`}`;
}
