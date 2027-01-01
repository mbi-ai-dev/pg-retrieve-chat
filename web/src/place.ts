// Where the user is, in the part of the address after the "#" (docs/spec.md 3).
import { useSyncExternalStore } from "react";

export type Tab = "chat" | "papers";

/** What the Papers tab shows: a folder ("" is all) and the filters, order included. */
export interface PapersPlace { folder: string; wanted: Record<string, string> }

const subscribe = (changed: () => void) => {
  addEventListener("hashchange", changed);
  return () => removeEventListener("hashchange", changed);
};
export const useHash = () => useSyncExternalStore(subscribe, () => location.hash);

export const tabOf = (hash: string): Tab => (/^#\/papers(?:[/?]|$)/.test(hash) ? "papers" : "chat");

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
