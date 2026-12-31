// The page: list of conversations, questions and answers (docs/spec.md 3).
import { Answer } from "./answer.js";
import * as api from "./api.js";
import * as source from "./source.js";

const $ = (id) => document.getElementById(id);
const narrow = () => innerWidth < 1181;
let settings, chats = [], current = null, running = null, view = 0;

// small things --------------------------------------------------------------------------

let toast = 0;
function say(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toast);
  toast = setTimeout(() => ($("toast").hidden = true), 5000);
}

/** Ask to confirm, or for a name when `value` is given; null means no. */
function dialog(text, ok, value) {
  const [box, input] = [$("dialog"), $("dialog-input")];
  $("dialog-text").textContent = text;
  $("dialog-ok").textContent = ok;
  input.hidden = value === undefined;
  input.value = value ?? "";
  box.returnValue = "";
  box.showModal();
  if (value !== undefined) input.select();
  return new Promise((done) => {
    box.onclose = () => done(box.returnValue !== "ok" ? null : value === undefined ? true : input.value.trim() || null);
  });
}
$("dialog-input").onkeydown = (e) => {
  if (e.key === "Enter") { e.preventDefault(); $("dialog").close("ok"); }
};

const button = (text, props, label) => {
  const b = Object.assign(document.createElement("button"), props);
  b.textContent = text;
  if (label) b.setAttribute("aria-label", label);
  return b;
};

// sign-in: what was typed survives it ----------------------------------------------------

const DRAFT = "pg-retrieve-chat.draft";
let asking = false;

async function signInAgain() {
  if (asking) return;
  asking = true;
  if (await dialog("Your sign-in has ended. Your question is kept.", "Sign in")) {
    try { sessionStorage.setItem(DRAFT, $("ask").value); } catch { /* not allowed */ }
    location.href = "/auth/login";
  }
  asking = false;
}

function draft() {
  try {
    const kept = sessionStorage.getItem(DRAFT);
    sessionStorage.removeItem(DRAFT);
    return kept || "";
  } catch { return ""; }
}

async function signOut() {
  stop();
  location.href = (await api.signOut()).address;
}

// conversations -------------------------------------------------------------------------

const title = (c) => c.metadata?.title || "Conversation";

function drawList() {
  $("list").replaceChildren(...chats.map((c) => {
    const li = document.createElement("li");
    li.className = c.id === current ? "on" : "";
    li.append(
      button(title(c), { onclick: () => openChat(c.id), title: title(c) }),
      button("✎", { className: "dots", onclick: () => rename(c) }, `Rename ${title(c)}`),
      button("✕", { className: "dots", onclick: () => remove(c) }, `Delete ${title(c)}`));
    return li;
  }));
  const chat = chats.find((c) => c.id === current);
  $("name").textContent = chat ? title(chat) : "New question";
}

async function loadList(older) {
  const found = await api.conversations(older ? chats.at(-1)?.id : null);
  chats = older ? [...chats, ...found.data] : found.data;
  $("more").hidden = !found.has_more;
  drawList();
}

async function rename(chat) {
  const name = await dialog("Name of the conversation", "Rename", title(chat));
  if (!name) return;
  Object.assign(chat, await api.rename(chat.id, name));
  drawList();
}

async function remove(chat) {
  if (!(await dialog(`Delete “${title(chat)}”? This cannot be undone.`, "Delete"))) return;
  if (chat.id === current) stop();
  await api.remove(chat.id);
  chats = chats.filter((c) => c.id !== chat.id);
  if (chat.id === current) fresh();
  else drawList();
}

function leave() {
  stop();
  source.close();
  if (narrow()) document.body.classList.add("shut");
  return ++view;
}

function fresh() {
  leave();
  current = null;
  const box = document.createElement("div");
  box.className = "eg";
  const name = document.createElement("p");
  name.className = "name";
  name.textContent = [settings.page.title, settings.page.subtitle].filter(Boolean).join(" – ");
  const h = document.createElement("h2");
  h.textContent = settings.page.question;
  const p = document.createElement("p");
  p.textContent = settings.can_read ? settings.page.intro
    : "You are signed in, but there are no documents yet that you may read. Please ask for access.";
  box.append(name, h, p, ...settings.page.examples.map((q) => button(q, { onclick: () => ask(q) })));
  $("log").replaceChildren(box);
  drawList();
  $("ask").focus();
}

async function openChat(id) {
  const mine = leave();
  current = id;
  drawList();
  const items = await api.items(id);
  if (mine !== view) return;
  $("log").replaceChildren();
  let answer = null;
  const done = () => answer?.finish({ status: "completed" });
  for (const item of items) {
    if (item.role === "user") {
      done();
      answer = add(item.content[0].text);
    } else answer?.items.push(item);
  }
  done();
  $("talk").scrollTop = $("talk").scrollHeight;
}

// questions -----------------------------------------------------------------------------

function add(question) {
  if (!$("log").querySelector(".q")) $("log").replaceChildren();
  const q = document.createElement("div");
  q.className = "q";
  q.textContent = question;
  const answer = new Answer(source.open);
  $("log").append(q, answer.box);
  answer.draw();
  return answer;
}

async function ask(question) {
  if (running) return;
  const mine = view, control = new AbortController(), talk = $("talk");
  const answer = add(question);
  running = { control, answer };
  $("go").textContent = "Stop";
  $("ask").value = "";
  size();
  talk.scrollTop = talk.scrollHeight;
  const body = { model: settings.agents[0], input: question };
  if (current) body.conversation = current;
  let ended = false;
  try {
    await api.ask(body, (event) => {
      if (mine !== view) return;
      const id = event.response?.conversation?.id;
      if (id && id !== current) current = id;
      const low = talk.scrollHeight - talk.scrollTop - talk.clientHeight < 80;
      ended ||= ["response.completed", "response.incomplete", "response.failed"].includes(event.type);
      answer.on(event);
      if (low) requestAnimationFrame(() => (talk.scrollTop = talk.scrollHeight));
    }, control.signal);
    if (!ended) answer.finish({ status: "failed", error: { message: "The connection was lost. The answer is incomplete." } });
  } catch (error) {
    if (error.name === "AbortError") answer.finish({ status: "incomplete", incomplete_details: { reason: "cancelled" } });
    else {
      const busy = error.code === "conversation_busy";
      answer.finish({ status: "failed", error: { message: busy
        ? "Another answer in this conversation is still being written. Please try again in a moment."
        : error instanceof api.CallError ? error.message : "The connection was lost. The answer is incomplete." } });
      if (mine === view && !$("ask").value) { $("ask").value = question; size(); }
      if (error.code === "signed_out") signInAgain();
      else if (!(error instanceof api.CallError)) console.error(error);
    }
  } finally {
    running = null;
    $("go").textContent = "Ask";
    loadList().catch(() => {});
  }
}

function stop() {
  running?.control.abort();
}

function size() {
  const box = $("ask");
  box.style.height = "44px";
  box.style.height = `${Math.min(box.scrollHeight, 200)}px`;
}

// start ---------------------------------------------------------------------------------

$("form").onsubmit = (e) => {
  e.preventDefault();
  if (running) return stop();
  const question = $("ask").value.trim();
  if (question && settings) ask(question);
};
$("ask").oninput = size;
$("ask").onkeydown = (e) => {
  if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
  e.preventDefault();
  if (!running) $("form").requestSubmit();
};
$("menu").onclick = (e) => { e.stopPropagation(); document.body.classList.toggle("shut"); };
$("new").onclick = fresh;
$("more").onclick = () => loadList(true);
$("close").onclick = () => source.close();
document.addEventListener("say", (e) => say(e.detail));
document.addEventListener("click", (e) => {
  if (narrow() && !e.target.closest("nav, dialog")) document.body.classList.add("shut");
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && source.isOpen() && !$("dialog").open) source.close();
});
window.addEventListener("unhandledrejection", (e) => {
  if (!(e.reason instanceof api.CallError)) return;
  e.preventDefault();
  if (e.reason.code === "signed_out") signInAgain();
  else say(e.reason.message);
});

try {
  settings = await api.session();
  document.title = $("title").textContent = settings.page.title;
  $("subtitle").textContent = settings.page.subtitle;
  if (settings.page.logo) {
    $("logo").src = "/static/brand/logo";
    $("logo").hidden = false;
  }
  $("notice").textContent = settings.page.notice;
  $("test").hidden = !settings.test_mode;
  $("user").hidden = settings.test_mode;
  $("user-name").textContent = settings.name;
  $("sign-out").onclick = signOut;
  source.setup(settings);
  if (!narrow()) document.body.classList.remove("shut");
  fresh();
  $("ask").value = draft();
  size();
  await loadList();
} catch (error) {
  if (error.code === "signed_out") location.href = "/auth/login";
  else $("log").textContent = error.message;
}
