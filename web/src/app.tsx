// The page: list of conversations, questions and answers (docs/spec.md 3).
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Answer, Turn } from "./answer";
import * as api from "./api";
import type { Conversation, Listed, Session } from "./api";
import { exact, isCommand, offered, type Command } from "./commands";
import { Dialog, type Question } from "./dialog";
import { Folders, Papers, useCollections } from "./papers";
import { papersHash, papersPlace, tabOf, topicsHash, topicsPlace, useHash, type Tab } from "./place";
import { SourcePanel, type Shown } from "./source";
import { Tokens } from "./tokens";
import { Topics, TopicTree, useTopics } from "./topics";

const DRAFT = "pg-retrieve-chat.draft";
const ENDS = ["response.completed", "response.incomplete", "response.failed"];
const narrow = () => innerWidth < 1181;
const title = (c: Conversation) => c.metadata?.title || "Conversation";

const idOf = (paper: Shown | null | undefined) => (paper ? `${paper.source.collection}/${paper.source.doc_id}` : null);

/** What was typed before signing in again. */
function takeDraft(): string {
  try {
    const kept = sessionStorage.getItem(DRAFT);
    sessionStorage.removeItem(DRAFT);
    return kept ?? "";
  } catch { return ""; }
}

/** Load the session first: without one there is nothing to show. */
export function App() {
  const [settings, setSettings] = useState<Session | null>(null);
  const [failed, setFailed] = useState("");
  useEffect(() => {
    api.session().then((found) => {
      document.title = found.page.title;
      setSettings(found);
    }, (error: api.CallError) => {
      if (error.code === "signed_out") location.href = "/auth/login";
      else setFailed(error.message);
    });
  }, []);
  if (settings) return <Chat settings={settings} />;
  return <div id="app" className="shut"><main><div id="talk"><div className="wrap" id="log">{failed}</div></div></main></div>;
}

function Chat({ settings }: { settings: Session }) {
  const [chats, setChats] = useState<Conversation[]>([]);
  const [older, setOlder] = useState(false);
  const [current, setCurrent] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [running, setRunning] = useState(false);
  const [text, setText] = useState(takeDraft);
  const [shown, setShown] = useState<(Shown & { key: number }) | null>(null);
  const [shut, setShut] = useState(narrow);
  const [toast, setToast] = useState<{ text: string } | null>(null);
  const [question, setQuestion] = useState<Question | null>(null);

  // What running calls need to know as it is now, not as it was when they started.
  const hash = useHash();
  const withTopics = settings.topics !== null;
  const tab = tabOf(hash, withTopics);
  const places = useRef({ chat: "#/chat", papers: "#/papers", topics: "#/topics" }); // each tab comes back to its own
  places.current[tab] = hash || "#/chat";
  const papersAt = places.current.papers;
  const place = useMemo(() => papersPlace(papersAt), [papersAt]);
  const topicsAt = places.current.topics;
  const topicPlace = useMemo(() => topicsPlace(topicsAt), [topicsAt]);
  const library = useCollections(tab !== "chat");
  const topics = useTopics(tab === "topics");
  const [papers, setPapers] = useState<Partial<Record<Tab, (Shown & { key: number }) | null>>>({}); // opened in each tab

  const [keys, setKeys] = useState(false); // the window for personal tokens
  const [picked, setPicked] = useState(0); // in the list of commands
  const [hushed, setHushed] = useState(false); // the list was closed with Escape

  const now = useRef({ view: 0, current: null as string | null, text: "", control: null as AbortController | null, asking: false });
  const talk = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const opened = useRef(0);
  now.current.text = text;

  const say = useCallback((said: string) => setToast({ text: said }), []);
  const show = useCallback((source: Shown["source"], sentence: string) =>
    setShown({ source, sentence, key: ++opened.current }), []);
  const close = useCallback(() => setShown(null), []);
  const openPaper = async (tab: Tab, { collection, doc_id }: Listed) => {
    const key = ++opened.current;
    const found = await api.about(collection, doc_id);
    if (key !== opened.current) return; // another one was opened meanwhile
    setPapers((papers) => ({ ...papers, [tab]: {
      key, sentence: "", total: found.total_pages, whole: found.text, about: found,
      source: {
        collection, doc_id, server: "core", title: found.title || doc_id, pages: found.paged ? [1, 1] : null,
        ...(found.url && { url: found.url }), ...(found.version && { version: found.version }),
        ...(found.rights && { rights: found.rights }),
      },
    } }));
  };
  const dialog = useCallback((text: string, ok: string, value?: string) =>
    new Promise<string | null>((done) => setQuestion({
      text, ok, ...(value !== undefined && { value }),
      done: (answer) => { setQuestion(null); done(answer); },
    })), []);
  const choose = (id: string | null) => {
    now.current.current = id;
    setCurrent(id);
  };
  const stop = () => now.current.control?.abort();
  const down = () => talk.current && (talk.current.scrollTop = talk.current.scrollHeight);

  const signInAgain = useCallback(async () => {
    if (now.current.asking) return;
    now.current.asking = true;
    if ((await dialog("Your sign-in has ended. Your question is kept.", "Sign in")) !== null) {
      try { sessionStorage.setItem(DRAFT, now.current.text); } catch { /* not allowed */ }
      location.href = "/auth/login";
    }
    now.current.asking = false;
  }, [dialog]);

  const closeKeys = useCallback(() => setKeys(false), []);
  const failed = useCallback((error: unknown) => {
    if (!(error instanceof api.CallError) || error.code !== "signed_out") return false;
    void signInAgain();
    return true;
  }, [signInAgain]);

  const signOut = async () => {
    stop();
    location.href = (await api.signOut()).address;
  };

  // conversations -------------------------------------------------------------------------

  const loadList = useCallback(async (after?: string) => {
    const found = await api.conversations(after);
    setChats((chats) => (after ? [...chats, ...found.data] : found.data));
    setOlder(found.has_more);
  }, []);

  const rename = async (chat: Conversation) => {
    const name = await dialog("Name of the conversation", "Rename", title(chat));
    if (!name) return;
    const changed = await api.rename(chat.id, name);
    setChats((chats) => chats.map((c) => (c.id === chat.id ? { ...c, ...changed } : c)));
  };

  const remove = async (chat: Conversation) => {
    if ((await dialog(`Delete “${title(chat)}”? This cannot be undone.`, "Delete")) === null) return;
    if (chat.id === now.current.current) stop();
    await api.remove(chat.id);
    setChats((chats) => chats.filter((c) => c.id !== chat.id));
    if (chat.id === now.current.current) fresh();
  };

  const leave = () => {
    stop();
    close();
    if (narrow()) setShut(true);
    return ++now.current.view;
  };

  const fresh = () => {
    leave();
    choose(null);
    setTurns([]);
    input.current?.focus();
  };

  const openChat = async (id: string) => {
    const mine = leave();
    choose(id);
    const items = await api.items(id);
    if (mine !== now.current.view) return;
    const found: Turn[] = [];
    for (const item of items) {
      if (item.role === "user") found.push(new Turn(item.content?.[0]?.text ?? ""));
      else found.at(-1)?.items.push(item);
    }
    for (const turn of found) turn.finish({ status: "completed" });
    setTurns(found);
    requestAnimationFrame(down);
  };

  // questions -----------------------------------------------------------------------------

  const ask = async (asked: string) => {
    if (now.current.control) return;
    const mine = now.current.view, control = new AbortController(), turn = new Turn(asked);
    now.current.control = control;
    setRunning(true);
    setTurns((turns) => [...turns, turn]);
    setText("");
    requestAnimationFrame(down);
    const chat = now.current.current;
    let ended = false;
    try {
      await api.ask({ model: settings.agents[0], input: asked, ...(chat && { conversation: chat }) }, (event) => {
        if (mine !== now.current.view) return;
        const id = event.response?.conversation?.id;
        if (id && id !== now.current.current) choose(id);
        const at = talk.current;
        const low = at && at.scrollHeight - at.scrollTop - at.clientHeight < 80;
        ended ||= ENDS.includes(event.type);
        turn.on(event);
        if (low) requestAnimationFrame(down);
      }, control.signal);
      if (!ended) turn.finish({ status: "failed", error: { message: "The connection was lost. The answer is incomplete." } });
    } catch (error) {
      if (api.isAbort(error)) turn.finish({ status: "incomplete", incomplete_details: { reason: "cancelled" } });
      else {
        const known = error instanceof api.CallError ? error : null;
        turn.finish({ status: "failed", error: { message: known?.code === "conversation_busy"
          ? "Another answer in this conversation is still being written. Please try again in a moment."
          : known?.message ?? "The connection was lost. The answer is incomplete." } });
        if (mine === now.current.view) {
          now.current.text ||= asked; // also for signing in again, before the next drawing
          setText((typed) => typed || asked);
        }
        if (known?.code === "signed_out") void signInAgain();
        else if (!known) console.error(error);
      }
    } finally {
      now.current.control = null;
      setRunning(false);
      loadList().catch(() => {});
    }
  };

  // commands ------------------------------------------------------------------------------

  const commands: Command[] = [
    { name: "papers", words: "words", about: "Look through the papers, by words in the title",
      run: (words) => { location.hash = words ? papersHash({ folder: "", wanted: { title: words } }) : places.current.papers; } },
    ...(withTopics ? [
      { name: "topics", words: "name", about: "Look through the topics, or find one by its name",
        run: (find: string) => { location.hash = find ? topicsHash({ topic: "", graph: false, find, wanted: {} })
          : topicsHash({ ...topicPlace, graph: false }); } },
      { name: "graph", about: "Show the topics as a graph",
        run: () => { location.hash = topicsHash({ ...topicPlace, graph: true }); } },
    ] : []),
    { name: "new", about: "Start a new conversation", run: fresh },
    ...(settings.test_mode ? [] : [{ name: "tokens", about: "Make or revoke tokens for other programs", run: () => setKeys(true) }]),
    { name: "help", about: "Show the commands", run: () => write("/") },
  ];
  const offers = hushed ? [] : offered(text, commands);
  const at = Math.min(picked, offers.length - 1);

  const write = (next: string) => {
    setText(next);
    setPicked(0);
    setHushed(false);
  };
  const command = (chosen?: Command) => {
    const found = exact(text, commands) ?? (chosen && { command: chosen, words: "" });
    if (!found) {
      say(`There is no command “${text.trim().split(/\s/)[0]}”. To ask it as a question, put a space before it.`);
      return;
    }
    write("");
    found.command.run(found.words);
  };
  /** Keys that belong to the list of commands; true when one was used. */
  const inList = (key: string): boolean => {
    const chosen = offers[at];
    if (!chosen) return false;
    if (key === "ArrowDown") setPicked((at + 1) % offers.length);
    else if (key === "ArrowUp") setPicked((at + offers.length - 1) % offers.length);
    else if (key === "Escape") setHushed(true);
    else if (key === "Tab" && !/\s/.test(text)) write(`/${chosen.name}${chosen.words ? " " : ""}`);
    else return false;
    return true;
  };

  // the page ------------------------------------------------------------------------------

  useEffect(() => {
    input.current?.focus();
    void loadList();
  }, [loadList]);

  useLayoutEffect(() => {
    const box = input.current;
    if (!box) return;
    box.style.height = "44px";
    box.style.height = `${Math.min(box.scrollHeight, 200)}px`;
  }, [text]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    const click = (e: MouseEvent) => {
      if (narrow() && e.target instanceof Element && !e.target.closest("#nav, dialog, #menu")) setShut(true);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || document.querySelector("dialog[open]")) return;
      const tab = tabOf(location.hash, withTopics);
      if (tab === "chat") close();
      else setPapers((papers) => ({ ...papers, [tab]: null }));
    };
    // calls that a click started and nobody waits for
    const rejected = (e: PromiseRejectionEvent) => {
      if (!(e.reason instanceof api.CallError)) return;
      e.preventDefault();
      if (e.reason.code === "signed_out") void signInAgain();
      else say(e.reason.message);
    };
    document.addEventListener("click", click);
    document.addEventListener("keydown", key);
    window.addEventListener("unhandledrejection", rejected);
    return () => {
      document.removeEventListener("click", click);
      document.removeEventListener("keydown", key);
      window.removeEventListener("unhandledrejection", rejected);
    };
  }, [close, say, signInAgain, withTopics]);

  const chat = chats.find((c) => c.id === current);
  const { page } = settings;

  return (
    <div id="app" className={shut ? "shut" : ""}>
      <nav id="nav" aria-label={{ chat: "Conversations", papers: "Folders", topics: "Topics" }[tab]}>
        <div id="brand">
          {page.logo && <img id="logo" alt="" src="/static/brand/logo" />}
          <div><h1 id="title">{page.title}</h1><p id="subtitle">{page.subtitle}</p></div>
        </div>
        <div className="part" hidden={tab !== "chat"}>
        <button type="button" id="new" onClick={fresh}>New question</button>
        <ul id="list">
          {chats.map((c) => (
            <li key={c.id} className={c.id === current ? "on" : ""}>
              <button type="button" title={title(c)} onClick={() => void openChat(c.id)}>{title(c)}</button>
              <button type="button" className="dots" aria-label={`Rename ${title(c)}`} onClick={() => void rename(c)}>✎</button>
              <button type="button" className="dots" aria-label={`Delete ${title(c)}`} onClick={() => void remove(c)}>✕</button>
            </li>
          ))}
        </ul>
        {older && <button type="button" id="more" onClick={() => void loadList(chats.at(-1)?.id)}>Show older</button>}
        <small>Only you can see your conversations.</small>
        </div>
        <div className="part" hidden={tab !== "papers"}>
          {library && <Folders root={library.root} place={place} chosen={() => { if (narrow()) setShut(true); }} />}
        </div>
        <div className="part" hidden={tab !== "topics"}>
          {topics && <TopicTree topics={topics} place={topicPlace} chosen={() => { if (narrow()) setShut(true); }} />}
        </div>
        {!settings.test_mode && (
          <div id="user"><span id="user-name">{settings.name}</span>
            <button type="button" id="to-tokens" onClick={() => setKeys(true)}>Tokens</button>
            <button type="button" id="sign-out" onClick={() => void signOut()}>Sign out</button></div>
        )}
      </nav>
      <main>
        <header>
          <button type="button" id="menu" aria-label="Show or hide the left side" onClick={() => setShut(!shut)}>☰</button>
          <div className="tabs" role="navigation" aria-label="Parts of the page">
            <a id="to-chat" href={places.current.chat} aria-current={tab === "chat" ? "page" : undefined}>Chat</a>
            <a id="to-papers" href={places.current.papers} aria-current={tab === "papers" ? "page" : undefined}>Papers</a>
            {withTopics && <a id="to-topics" href={places.current.topics} aria-current={tab === "topics" ? "page" : undefined}>Topics</a>}
          </div>
          <strong id="name">{tab !== "chat" ? "" : chat ? title(chat) : "New question"}</strong>
          {settings.test_mode && <span id="test">Test mode</span>}
        </header>
        <div id="talk" tabIndex={-1} ref={talk} hidden={tab !== "chat"}>
          <div className="wrap" id="log">
            {turns.map((turn) => (
              <div key={turn.id}><div className="q">{turn.question}</div><Answer turn={turn} show={show} say={say} /></div>
            ))}
            {!turns.length && current === null && <Welcome settings={settings} ask={(q) => void ask(q)} />}
          </div>
        </div>
        <form id="form" ref={form} hidden={tab !== "chat"} onSubmit={(e) => {
          e.preventDefault();
          if (running) stop();
          else if (isCommand(text)) command(offers[at]);
          else if (text.trim()) void ask(text.trim());
        }}>
          {offers.length > 0 && (
            <ul id="commands" role="listbox" aria-label="Commands">
              {offers.map((c, i) => (
                <li key={c.name} id={`command-${c.name}`} role="option" aria-selected={i === at}
                  onMouseDown={(e) => e.preventDefault()} onClick={() => {
                    if (c.words && !exact(text, commands)?.words) write(`/${c.name} `);
                    else command(c);
                  }}>
                  <b>/{c.name}{c.words && <i> [{c.words}]</i>}</b><span>{c.about}</span>
                </li>
              ))}
            </ul>
          )}
          <div className="wrap">
            <textarea id="ask" rows={1} aria-label="Your question" placeholder="Ask a question, or type / for commands" ref={input}
              aria-controls="commands" aria-autocomplete="list" aria-activedescendant={offers[at] && `command-${offers[at].name}`}
              value={text} onChange={(e) => write(e.target.value)}
              onKeyDown={(e) => {
                if (!e.nativeEvent.isComposing && !e.shiftKey && inList(e.key)) {
                  e.preventDefault();
                  e.stopPropagation();
                  return;
                }
                if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
                e.preventDefault();
                if (isCommand(text)) command(offers[at]);
                else if (!running) form.current?.requestSubmit();
              }} />
            <button className="go" id="go">{running ? "Stop" : "Ask"}</button>
          </div>
          <p id="notice">{page.notice}</p>
        </form>
        <div id="papers" tabIndex={-1} hidden={tab !== "papers"}>
          {library ? (
            <Papers {...library} filters={settings.filters} place={place} open={(d) => void openPaper("papers", d)}
              current={idOf(papers.papers)} />
          ) : tab === "papers" && <div className="wrap"><p>Loading …</p></div>}
        </div>
        {withTopics && (
          <div id="topics" tabIndex={-1} hidden={tab !== "topics"}>
            {library && topics ? (
              <Topics topics={topics} field={settings.topics!} collections={library.collections} filters={settings.filters}
                place={topicPlace} shown={tab === "topics"} open={(d) => void openPaper("topics", d)} current={idOf(papers.topics)} />
            ) : tab === "topics" && <div className="wrap"><p>Loading …</p></div>}
          </div>
        )}
      </main>
      {shown && <SourcePanel key={`c${shown.key}`} shown={shown} settings={settings} close={close} say={say} hidden={tab !== "chat"} />}
      {(["papers", "topics"] as const).map((of) => {
        const paper = papers[of];
        return paper && <SourcePanel key={`p${paper.key}`} shown={paper} settings={settings} say={say} hidden={tab !== of}
          close={() => setPapers((papers) => ({ ...papers, [of]: null }))} />;
      })}
      {keys && <Tokens close={closeKeys} confirm={dialog} failed={failed} />}
      {question && <Dialog question={question} />}
      <div id="toast" role="status" hidden={!toast}>{toast?.text}</div>
    </div>
  );
}

function Welcome({ settings: { page, can_read }, ask }: { settings: Session; ask: (question: string) => void }) {
  return (
    <div className="eg">
      <p className="name">{[page.title, page.subtitle].filter(Boolean).join(" – ")}</p>
      <h2>{page.question}</h2>
      <p>{can_read ? page.intro
        : "You are signed in, but there are no documents yet that you may read. Please ask for access."}</p>
      {page.examples.map((q) => <button type="button" key={q} onClick={() => ask(q)}>{q}</button>)}
    </div>
  );
}
