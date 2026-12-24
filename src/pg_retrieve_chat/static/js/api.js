// The calls of docs/spec.md 5.

export class CallError extends Error {
  constructor(status, error) {
    super(error?.message || "The service does not answer. Please try again later.");
    this.status = status;
    this.code = error?.code;
  }
}

async function call(method, path, body, signal) {
  let answer;
  try {
    answer = await fetch(path, {
      method, signal,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new CallError(0, null);
  }
  if (!answer.ok) {
    const problem = await answer.json().catch(() => null);
    throw new CallError(answer.status, problem?.error);
  }
  return answer;
}

const json = async (...args) => (await call(...args)).json();
const part = encodeURIComponent;

export const session = () => json("GET", "/api/session");
export const signOut = () => json("POST", "/auth/logout", {});
export const conversations = (after) =>
  json("GET", "/api/conversations" + (after ? `?after=${part(after)}` : ""));
export const rename = (id, title) => json("POST", `/api/conversations/${part(id)}`, { title });
export const remove = (id) => json("DELETE", `/api/conversations/${part(id)}`);
export const page = (collection, doc, number) =>
  json("GET", `/api/documents/${collection.split("/").map(part).join("/")}/${part(doc)}?page=${number}`);

export async function items(id) {
  const all = [];
  for (let after = ""; ;) {
    const found = await json("GET", `/api/conversations/${part(id)}/items${after && `?after=${part(after)}`}`);
    all.push(...found.data);
    if (!found.has_more) return all;
    after = found.last_id;
  }
}

/** Ask, and give each event of the answer to `on`. */
export async function ask(body, on, signal) {
  const answer = await call("POST", "/api/responses", body, signal);
  const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
  let held = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    held += value;
    const events = held.split("\n\n");
    held = events.pop();
    for (const event of events) {
      const data = event.split("\n").filter((l) => l.startsWith("data: ")).map((l) => l.slice(6));
      if (data.length) on(JSON.parse(data.join("\n")));
    }
  }
}
