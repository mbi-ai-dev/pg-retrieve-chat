// The calls of docs/spec.md 5.

export interface Session {
  test_mode: boolean;
  name: string;
  can_read: boolean;
  /** For a user who may read nothing, where access can be requested. */
  access: Access | null;
  agents: string[];
  page: {
    title: string; subtitle: string; question: string; intro: string; notice: string;
    examples: string[]; logo: boolean;
  };
  pdf_sites: string[];
  library_access: { label: string; template: string; hint?: string }[];
  open_rights: string[];
  filters: Filter[];
  /** The field that holds the topics of a document, if there is a topic browser. */
  topics: string | null;
  /** Whether the server has the pictures of the texts. */
  pictures: boolean;
}
/** What the window for asking for access shows; `since` is the time of an open request. */
export interface Access { name: string; email: string | null; intro: string; notice: string; since: string | null }
/** A topic as in the file of the deployment. */
export interface Topic {
  id: string; title: string; parent?: string; description?: string; related?: string[];
  page?: { collection: string; doc_id: string };
}
/** A field to filter the list of documents by. */
export interface Filter { field: string; label: string; values: string[] }
export interface Collection { name: string; description: string; documents: number; fields: Record<string, string> }
export interface Listed {
  collection: string; doc_id: string; title: string | null; summary?: string | null;
  fields?: Record<string, string | number | (string | number)[] | null>;
}
export interface Token {
  id: number; label: string; created_at: string; expires_at: string; last_used_at: string | null; read_only: boolean;
}
/** How to cite a document. */
export interface Reference { line: string; publisher: string | null; bibtex: string }
/** What is known of a document besides its pages. */
export interface About {
  collection: string; doc_id: string; title: string | null; version: string | null; rights: string | null;
  url: string | null; total_pages: number | null; paged: boolean; text: string | null;
  reference: Reference | null; abstract: string | null; sections: Section[];
}
/** A heading of a document: its line in the whole text, and its page where that is known. */
export interface Section { title: string; depth: number; line: number; page: number | null }
export interface Conversation { id: string; metadata?: { title?: string } }
interface Paged<T> { data: T[]; has_more: boolean; last_id?: string }

/** Where a citation points to, as the agent gives it. */
export interface Source {
  handle?: string; server?: string; collection: string; doc_id: string;
  pages?: [number, number] | null; lines?: [number, number] | null; heading_path?: string[];
  rights?: string; version?: string; url?: string; title?: string;
}
export interface Annotation {
  start_index: number; end_index: number; title?: string; url?: string; pg_retrieve?: Source;
}
export interface Part { type: string; text: string; annotations?: Annotation[] }
export interface Item {
  type?: string; role?: string; content?: Part[];
  name?: string; server_label?: string; status?: string; arguments?: string; output?: string | null;
  error?: { content?: unknown } | null;
}
export interface Outcome {
  status: string;
  incomplete_details?: { reason?: string } | null;
  error?: { message?: string } | null;
  output?: Item[];
  conversation?: { id?: string };
}
export interface StreamEvent {
  type: string; output_index: number; item: Item; part: Part; delta: string; annotation: Annotation;
  response?: Outcome;
}
export interface TextPage { text: string | null; lines: [number, number] }

interface Problem { message?: string; code?: string }

export class CallError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  constructor(status: number, error?: Problem | null) {
    super(error?.message || "The service does not answer. Please try again later.");
    this.status = status;
    this.code = error?.code;
  }
}

export const isAbort = (error: unknown) => error instanceof DOMException && error.name === "AbortError";

async function call(method: string, path: string, body?: object, signal?: AbortSignal): Promise<Response> {
  let answer: Response;
  try {
    answer = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      ...(body && { body: JSON.stringify(body) }),
      ...(signal && { signal }),
    });
  } catch (error) {
    if (isAbort(error)) throw error;
    throw new CallError(0);
  }
  if (!answer.ok) {
    const problem = (await answer.json().catch(() => null)) as { error?: Problem } | null;
    throw new CallError(answer.status, problem?.error);
  }
  return answer;
}

const json = async <T,>(method: string, path: string, body?: object): Promise<T> =>
  (await call(method, path, body)).json() as Promise<T>;
const part = encodeURIComponent;

export const session = () => json<Session>("GET", "/chat/session");
export const signOut = () => json<{ address: string }>("POST", "/auth/logout", {});
export const requestAccess = (institute: string, reason: string) =>
  json<{ since: string }>("POST", "/chat/access-request", { institute, reason });
export const conversations = (after?: string) =>
  json<Paged<Conversation>>("GET", "/chat/conversations" + (after ? `?after=${part(after)}` : ""));
export const rename = (id: string, title: string) =>
  json<Partial<Conversation>>("POST", `/chat/conversations/${part(id)}`, { title });
export const remove = (id: string) => json("DELETE", `/chat/conversations/${part(id)}`);
export const page = (collection: string, doc: string, number: number) =>
  json<TextPage>("GET", `${documentPath(collection, doc)}?page=${number}`);

const documentPath = (collection: string, doc: string) =>
  `/chat/documents/${collection.split("/").map(part).join("/")}/${part(doc)}`;
export const collections = async () =>
  (await json<{ collections: Collection[] }>("GET", "/chat/collections")).collections;
export const topics = async () => (await json<{ topics: Topic[] }>("GET", "/chat/topics")).topics;
export const documents = (wanted: Record<string, string>) =>
  json<{ documents: Listed[]; next: string | null }>("GET", `/chat/documents?${new URLSearchParams(wanted)}`);
export const picture = (collection: string, doc: string, page: number | null, link: string) =>
  `${documentPath(collection, doc).replace("documents", "pictures")}?${new URLSearchParams({ link, ...(page && { page: String(page) }) })}`;
export const about = (collection: string, doc: string) => json<About>("GET", documentPath(collection, doc));

export const tokens = async () => (await json<{ tokens: Token[] }>("GET", "/chat/tokens")).tokens;
export const createToken = (label: string, days: number) =>
  json<{ token: string }>("POST", "/chat/tokens", { label, days });
export const revokeToken = (id: number) => call("DELETE", `/chat/tokens/${id}`);

export async function items(id: string): Promise<Item[]> {
  const all: Item[] = [];
  for (let after = ""; ;) {
    const found = await json<Paged<Item>>("GET", `/chat/conversations/${part(id)}/items${after && `?after=${part(after)}`}`);
    all.push(...found.data);
    if (!found.has_more || !found.last_id) return all;
    after = found.last_id;
  }
}

/** Ask, and give each event of the answer to `on`. */
export async function ask(
  body: { model: string | undefined; input: string; conversation?: string },
  on: (event: StreamEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const answer = await call("POST", "/chat/responses", body, signal);
  const reader = answer.body!.getReader();
  const decoder = new TextDecoder();
  let held = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    held += decoder.decode(value, { stream: true });
    const events = held.split("\n\n");
    held = events.pop() ?? "";
    for (const event of events) {
      const data = event.split("\n").filter((l) => l.startsWith("data: ")).map((l) => l.slice(6));
      if (data.length) on(JSON.parse(data.join("\n")) as StreamEvent);
    }
  }
}
