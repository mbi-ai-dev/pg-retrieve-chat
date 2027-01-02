# pg-retrieve-chat: specification

Status: **draft, 2026-12-24.** Steps 1 to 7 of section 10
are built; of step 7, asking about a topic is not. "Proposed" marks choices that need a decision; section 11 lists them together with
what is still to be checked.

## 1. Purpose and scope

The chat page on top of `pg-retrieve-agent`: sign in, ask, watch the answer appear, check
its sources in the original, come back to earlier conversations.

- **No logic of its own about answers.** Search, model, citations, context and limits belong
  to the agent. The chat shows what the agent sends.
- **No copy of conversations.** The agent stores them. The chat holds only sign-in sessions.
- **General.** Names, texts, colours, agents and sign-in are configuration from a deployment
  package. This repository contains nothing specific to one institution.
- **Conversations are private** (decided 2026-12-24): only the user who started one sees it.
- **Not in scope:** uploading files, sharing conversations, administration, editing documents.

## 2. Architecture

```
browser ──── chat server ────► agent ────► core
  page         │  adds the user's token to each call
               ├──────────────────► core (text for the source panel)
               └────► sign-in service (OIDC)
```

- The **chat server** serves the page, handles the sign-in and forwards a fixed list of calls
  to the agent. The browser talks only to the chat server.
- **The browser never receives a token** of the sign-in. It gets a session cookie that scripts cannot read.
  A script smuggled into the page could then act only while the page is open, and only through
  the calls in section 5. Personal tokens are the one exception (7).
- For the source panel the chat server reads document text from the core, also with the user's
  token.
- Agent and core need no public address for this.

## 3. What the user sees

**First version**

- **Conversation list:** newest first, with rename and delete.
- **Question and answer:** the answer appears while it is written, with Markdown, tables and
  formulas. A button stops it. What was written until then stays.
- **Steps:** one line per tool call, such as "Searched: bottom flux asymmetry", folded away
  when the answer begins. A failed step is shown as failed, with what was to be read and
  the reason, such as "Reading ins1234, section 7.2 (failed: no such section)". The reason is the
  page's own wording for the error code; the text of the error is not shown.
- **Sources:** a citation is a small number in the text; the same source has the same number
  throughout an answer. Selecting it opens the source panel (3.1). Below the answer is the
  list of its sources.
- **One assistant** that searches everything the user may read (decided 2026-12-24). Users need
  not know where an answer is stored. A choice appears only when a deployment configures
  several agents, and is then fixed for a conversation.
- **Incomplete answers** say why: stopped, time limit, too many steps.
- Usable on a phone and with the keyboard; light and dark.

**Later:** feedback on answers (3.5), export, asking a
question again in a changed form, further languages for the page itself.

**Tabs** (wished for 2027-01-01): **Chat**, **Papers** (3.3), **Topics** and **Graph** (3.2),
at the top of the page, and after them a tab for each open paper.

- The list of conversations belongs to the Chat tab; in Papers the folders are in its place, in Topics the
  tree. Graph and the papers have the whole page; there the left side is closed, and ☰ opens it above them.
- Each tab has its own address after the `#`, so that the back button and bookmarks work. Who is not
  signed in arrives in the Chat tab after signing in, since the sign-in service does not get that part.
- Changing the tab does not stop an answer that is being written, and each tab keeps its place.
- Topics and Graph appear only when the deployment provides topics.

**Papers in tabs** (wished for 2027-01-01), as in a web browser:

- A paper selected in Papers, Topics or Graph opens in a tab of its own, over the whole page, with the same
  views as the source panel (3.1). One that is open already is not opened twice. Each tab has a button to
  close it, and keeps its page while another is shown.
- **A source in the chat** opens in such a tab at once (decided 2027-01-01; before, beside the answer), at the
  cited page and with the passage highlighted. "Back", or closing the tab, leads to the answer again.
  Citing the same paper again shows the new passage in its tab. Only a source from another server than
  the core, such as source code, has no address and still opens beside the answer.
- **A tab can be detached** (wished for 2027-01-01): a button on it moves the paper to a browser window of its own,
  at the same page, for example to read it next to the answer. The window has its own list of open papers.
  The highlighting is lost there, since the cited sentence is not put into an address. Not on a phone.
- A paper has an address with its collection, id and page, so the back button, a bookmark and opening it in
  another tab of the browser work. Who may not read it sees only that there is no such paper.
- Closing the shown one leads to its neighbour, or from the last one to the tab that was used before.
- The open papers come back when the page is loaded again. For this the browser keeps their addresses, no
  titles or texts, in the storage of that browser tab, until signing out.

**Commands** (decided 2027-01-01). A question that starts with `/`
is a command. The page carries it out itself; it never goes to the agent or the model.

| Command | What it does |
|---|---|
| `/papers [words]` | open Papers, with the words as title filter |
| `/topics [name]` | open Topics, with the name as search; only with topics |
| `/graph` | open Graph; only with topics |
| `/new` | start a new conversation |
| `/tokens` | open the personal tokens (7) |
| `/help` | list the commands |

Typing `/` shows the list to choose from, by keyboard or pointer, with only what the instance has;
`/help` shows the same list. An unknown command is not sent; the page says so. A question that has to
start with `/` gets a space before it. Commands also work while an answer is being written. Everything
that a command does has a button as well.

**Name and logo of an instance** (wished for 2026-12-30). The same package serves several
instances, which differ only in their configuration:

- `page.title` is the short name, in the browser tab and at the top of the conversation list;
  `page.subtitle` is an optional line below it, for example what the name stands for. On a narrow
  screen, where the list is closed, both stand above the first question.
- `page.logo` is an optional picture beside the name, on the dark background of the list, so it
  must be readable there. `page.icon` replaces the icon of the browser tab.
- Both are files of the deployment package (SVG, PNG or WebP), relative to the configuration file.
  The server refuses to start when one is missing. It serves them itself, so the content
  security policy stays as it is; the page learns only whether there is a logo, not its path.
- `page.color` is one optional colour, written `#rrggbb` (decided 2026-12-31). The server derives
  the shades of the list, buttons and links from it, for light and dark, and darkens or lightens
  each only as far as readable text needs, so the exact colour may not appear. They are served as
  `/static/brand/theme.css`.
- Not configurable: single shades, layout and own style sheets.

### 3.1 The source panel

Title, section and page of a source, in a tab of its own over the whole page (3), or beside the
answer for a source that has no address. The
user switches between two views of the same page (decided 2026-12-24):

- **Text:** the stored Markdown of the page. The paragraph or table row that shares most numbers
  and words with the cited statement is highlighted, when one stands out. This is a help for the
  eye, not a proof: a citation names a page, not a sentence. It comes from
  the core with the user's own rights. Proposed as the first view; the last choice is remembered.
- **PDF:** the original from its source, at the cited page. The passage is not highlighted there.

**The pages follow each other** (wished for 2027-01-02) and are read by scrolling, in both views.

- A line with its number begins each page. Only pages near the screen are loaded, and only a few of a PDF stay
  drawn, so a long thesis needs no more than a short note.
- What is being read does not move when pages above it get their height.
- The page in the middle of the screen is the shown one, in the address and for a change of the view.
- The page number is a field: a number and Enter lead there, one beyond the end to the last page.
  The buttons beside it, Home and End work as well.
- A page that has no text, or cannot be read, says so in its place.

**Contents and abstract** (wished for 2027-01-02). Two buttons lead into a document:

- **Contents** opens the list of its sections beside the text, on a narrow screen over it. Selecting one
  leads to its heading, in the PDF to its page. It is closed at first, and missing below three sections.
  The list is the outline that the core makes from the headings of the text. In a scan headings can be missing, or
  a line can be taken for one; the list is shown as it is.
- **Abstract** leads to the section of that name. Without one, the abstract of the catalogue is shown
  (`abstract` in the metadata) and named as such. Without either there is no button.

**When a view cannot be shown** (decided 2026-12-24), the panel says why and offers ways to get
the document with the rights the user has themselves:

| Button | Leads to | Shown |
|---|---|---|
| Open at the source | the publisher or repository, by DOI or address; there the network or sign-in of the user's institute applies | always |
| Library access, with the label from the configuration | the same address through the library's proxy | when configured and not an open document |

- Restricted text: the Text view shows the excerpt that the core allows, then these buttons.
- These links open in a new tab and only the address of the paper is passed on. The chat never
  handles publisher or library passwords and never fetches a document through a library, since
  its server must not hand out what only the user may read.
- The panel names the page to look for, because such links cannot open at a page.
- Library links are templates in the configuration (`library_access`: label, template and
  a list of publisher addresses, if it should not apply to all). There can be several.

**Page numbers** are those of the PDF file, because the printed number can differ. The panel says
"Page 2 of 14" (decided 2027-01-01), with this in the tooltip; a copied answer says "PDF page 37". The published version can have other pages than the preprint that was read;
the panel then names section and version too.

**In the list under an answer** a source is labelled with the id of its document and the page, as in
`ins1234:55`, or only the id when no page is known (decided 2027-01-01). "PDF page 55" there read as if
the PDF would open, while the text is the first view. A copied answer keeps the long form.

**A source without a page** (decided 2027-01-01), such as a web page or a summary, is looked up when it is
opened. A document without page data is shown as its whole text, with the passage highlighted as above.
One with pages opens at its first page, and the panel says that the cited page is not known. Where there
is no PDF to show, as for a summary, the button for it is off and its tooltip says so.

**The reference** (decided 2027-01-01) stands under the title: collaboration or authors, year, journal,
arXiv number and DOI, or the report number of a document that has neither, each only where the core has it.
Beside it:

- **Publisher** opens the DOI in a new tab, so that the published paper is one step away. Without a DOI
  there is no such link.
- **A copy button** puts the reference on the clipboard as BibTeX. Its key is the id of the document.
- The link to the file is called "Open PDF" when it leads to a PDF that the page can show.

The server makes the reference from the document's aliases (`doi`, `arxiv`, `report`) and its metadata
(`authors`, `collaborations`, `journal`, `year`). Besides the abstract nothing else of the metadata is passed on, and no outside
service is asked. Volume and page are missing as long as the core does not have them. A summary has no
identifiers of its own, so it gets no publisher link.

**Copy buttons** are symbols; what they copy is in the tooltip and is read out by screen readers.

**Figures in the text** (decided 2027-01-01). A converted text can refer to pictures by relative links, such as
`../../figures/x.png`. A deployment that has them names their folder in `documents.pictures`; the link
without its steps up is the path in there. Then the source panel shows them in the text, and a
click opens one in a new tab. Else, and where a file is missing, "[Figure: ...]" stands in the text.

- The server gives a picture only if the page that the user may read, asked from the core with the
  user's own rights, refers to it, and only PNG, JPEG, WebP or SVG below the folder, links followed.
- **SVG** (decided 2027-01-01) can hold scripts and addresses, and comes from the authors of the papers.
  Inside the text a browser runs and loads nothing of it. For one opened by itself every figure is sent with
  a policy of its own: no scripts, nothing from elsewhere, and a sandbox without the session.
- The folder can be a network folder. It is read by threads of its own and with a time limit, so that the
  chat goes on when it hangs.

**Which PDFs can be shown inside the page:** those from the sites listed in `pdf_sites`, if the
site lets other pages load its files. The browser fetches them directly.

### 3.2 The topic browser

Wished for by the user (2026-12-24): find documents without a question.

- **A tree of topics,** opened level by level, with a search for topic names. A document can
  belong to several topics.
- **A topic page:** a short description, subtopics and documents. A document opens in a
  tab of its own (3).
- **A graph of the topics** (wished for 2026-12-31), since 2027-01-01 a tab of its own over the whole page: areas,
  topics and subtopics as nodes, joined by the tree and by links between related topics.
  Selecting a node opens its topic page beside the graph. The view can be moved and enlarged, and
  the topic search marks its hits. Documents are not nodes.
- **The tree stays the first view** (decided 2027-01-01). It works on a phone, with the keyboard and with a
  screen reader; the graph shows nothing that the tree and the topic pages do not.
- **"Ask about this topic"** (not built: it needs a limit per conversation in the agent) starts a conversation limited to the documents of the topic and its
  subtopics. The limit is shown at the question and can be removed.
- **Numbers and lists contain only what the user may read,** since they would otherwise reveal
  hidden documents.

What it needs from outside the chat:

- **The tree and its assignment to documents.** Neither core nor agent has a taxonomy. Proposed
  2026-12-30: a deployment that has one keeps the tree (ids, names, descriptions, order) as a file
  in its deployment package, and the documents carry the ids in a metadata field that the core can
  filter by. Without one (decided 2027-01-01), a model proposes the tree once from the documents and
  somebody who knows the field corrects it. From then on it is a fixed file like any other, changed
  only on purpose and with stable ids; a model assigns the documents to its topics, with spot checks
  by people. One named person per deployment approves changes. All this happens outside the chat; the
  project's plan has it in version 2, in `pg-retrieve-wiki`. Where a
  deployment has only metadata such as categories, topics or years, a flat list by those could
  come earlier: the document list (3.3).
- **A limit per conversation in the agent,** as filter or topic, enforced in code like the
  agent's collections.

The chat shows the browser only when the deployment provides topics.

**The topics file** (decided 2027-01-01). JSON, named by `topics.file` in the configuration;
`topics.field` names the metadata field that holds the ids. The server refuses to start when the
file is missing or wrong: an id used twice, a `parent` or `related` that does not exist, or a loop in
the tree.

```json
{"topics": [
  {"id": "energy", "title": "Energy"},
  {"id": "storage", "parent": "energy", "title": "Storage",
   "description": "Batteries and heat stores", "related": ["salts"],
   "page": {"collection": "library/wiki", "doc_id": "topics.storage"}},
  {"id": "salts", "title": "Salts"}
]}
```

- `id` is the value in the documents and stays the same when a topic moves; it says nothing about the
  place in the tree. Only `parent` makes the tree, with one parent at most, and the order of the file
  is the order shown. `related` are the links of the graph; one side is enough. `page` is an optional
  document whose text is shown as the longer description, read with the user's own rights.
- **Documents of a topic** are those with its id or the id of a topic below it. The core compares
  whole values, so the server sends all these ids as a list.
  Collections without the field contribute none. A topic page has the filters of 3.3 except one by this
  field.
- **Places in the graph** are calculated once from the file, without chance, so the same file always
  gives the same picture. With a topic selected, its neighbours stand out. The links between related
  topics are drawn only for the selected one (decided 2027-01-01), since all of them cover the tree.
  Names keep their size on the screen; where they would cover each other, the selected topic, hits,
  neighbours and upper levels come first, and the others appear when the view is enlarged. The canvas cannot be used with
  the keyboard or a screen reader; it says so and points to the tree.
- **No numbers of documents** at first: the core does not count per value, and a fixed number in
  the file would count documents that the user may not read.
- Everybody who can sign in sees the names and descriptions in the file, also of topics where they
  may read nothing. A deployment must not put confidential names there.

### 3.3 The document list

Wished for by the user (2026-12-31): look through the documents without a question. It needs no
taxonomy and comes before the topic browser, which uses the same list on its topic pages.

- **Collections as folders** (wished for 2027-01-01). The names of collections are paths, such as
  `library/wiki`, so they are shown like the folders of a file system: on the left the folders, opened
  level by level, on the right the documents of the selected folder and of all folders below it. Only
  collections that the user may read appear, with their number of documents, and no folder without
  one. A path above the list leads back up, and the folders directly below stand before the documents,
  so that a phone, where the left side is closed, needs nothing else.
- **Browsing and opening only** (decided 2027-01-01): documents are not picked for a question, so the
  agent needs no change.
- **A list** of the documents the user may read: title, one-line summary where there is one, and
  the fields that the collection's profile names for lists. More are loaded on request, since the
  core pages with a cursor and gives no total.
- **Filters** by words in the title, by collection and by the fields that the deployment names:
  a choice for keywords, a range for years, a text field for persons. Active filters are shown and can
  be removed one by one. They are in the address of the page, so that a list can be kept as a
  bookmark or passed on; the reader sees only what they may read themselves.
- **Order** by title, or by a configured filter field that the core can sort by (`int`, `date`,
  `keyword`), such as the year.
- **Selecting a document** opens it in a tab of its own (3) at its first page. There is no cited
  statement, so nothing is highlighted. A document without page data is shown as its whole text.
- **Its web address** is made by the server from the document's `source` with the templates in
  `documents.links`, which are those of the agent's `citations.links` (`{url}` unless configured).
- **The kind of filter** follows from the field's type in the core: a range for `int` and `date`, a
  choice where values are configured, else a text field. A filter appears only where a collection in
  the folder declares the field.
- **Finding by content** stays with the question to the assistant. The title filter says so when it
  finds nothing.
- **Values to choose from** (decided 2027-01-01) are written in the configuration (`documents.filters`: field,
  label and values). The core reports only the five most frequent values of a field. Without values
  the user types one. Everybody who can sign in sees the configured values, so a deployment must not
  put confidential names there.

It needs nothing new from core or agent.

### 3.4 Users without access

Wish of the user (2027-01-01): somebody unknown who signs in can ask for access. Decided 2027-01-02:
the request becomes an issue in a project of the operator, and a person decides.

- **When:** the user is signed in, no collection is readable, and `access_requests` is configured. Then a
  window takes the place of the whole page. Without the configuration the chat only says that there is
  nothing to read.
- **The window** names the account with its name and email address as the core knows them from the sign-in
  (`/v1/me`); the user does not type them. The institute is optional, the purpose is needed. It says what is
  sent and, in the operator's words (`notice`), who receives it and how long it is kept.
- **The issue** has the label `access-request`, is confidential, and holds name, email address, account, what
  was typed, and the operator's `instructions`, for example where the group is managed.
- **One open request per person.** While it is open, the window shows its date instead of the form. Once
  the issue is closed, the same person can ask again.
- **Granting access is not done here.** The operator adds the person to the group that has the right in the
  core. The role comes with the next sign-in, which the window says. Nobody is notified by the chat.
- **No questions without access:** with `access_requests` the server asks the core before each question
  and refuses it when nothing is readable, so that the model does not explain an empty service.
- **The sign-in service must let unknown users in** for this: a role that it requires turns them away
  before they see the window (4).
- **The tracker is exchangeable** (wished for 2027-01-02). `tracker.kind` is `gitlab` or `github`. A further one,
  such as Jira, is one class in `tracker.py` that finds an open issue by its title, makes one, and quotes text
  in its own markup; it is added when a deployment needs it.
- **Personal data decides which one fits.** An issue holds name and email address, so the tracker has to be one
  where the operator may keep them. GitLab issues are made confidential. GitHub has no such setting: the
  repository has to be private, and everybody with access to it can read them.
- **The project should hold issues only.** GitLab has no token that can only make issues, so a token for
  a project with code or configuration could do more. The token is a secret of the chat server.
- **Text of users is quoted** as a block of code in the issue. Otherwise GitLab would carry out lines such as
  `/close`, and both would notify whoever is named with `@`.
- If the tracker does not answer, the window says so, and nothing is kept for later.
- Not in test mode, where everybody has the same identity.

### 3.5 Feedback (planned, next)

Wish of the user (2027-01-01). It uses the same tracker, with the label `feedback`.

- Below each answer: good or bad, and a comment. Before sending, the user sees everything that is sent.
- **Always sent:** versions of chat, agent and core, the core's configuration hash and its models, the agent's name,
  the ids of conversation and answer, the steps, and the ids and pages of the sources.
- **Sent if the user agrees,** with a box that is ticked beforehand or not (open): the question and the answer.
  Passages of restricted documents are not added beyond what the answer quotes.
- Open: whether name and email address are sent, or only on request for a reply.

## 4. Sign-in

OIDC, authorization code flow with PKCE and a client secret, done by the chat server.

- **One application for the whole chain.** The sign-in service issues the access
  token for the chat's own client. The core lists that client in its `audiences`, the agent
  passes the token on unchanged. No token exchange is needed. Tried on 2026-12-24
  with a real account: the token has the client as `aud`, the core accepts it, it lasts 20
  minutes, and it can be renewed for about 8 hours with a new refresh token each time.
- **Checks at sign-in.** `state` is bound to the browser by a cookie of ten minutes and works
  once. The ID token comes straight from the service over TLS; its issuer, audience, expiry and
  `nonce` are checked, but not its signature (OpenID Connect Core 3.1.3.7). The core checks the
  signature of every access token.
- **The session** is a random id in a cookie: `HttpOnly`, `Secure`, `SameSite=Lax`, prefix
  `__Host-`. The tokens stay in the memory of the chat server.
- **Sessions in memory.** This needs no database, but allows only one replica, and a
  restart signs everybody out. While the user is still signed in at the sign-in service, that
  should cost one redirect and no password. Conversations are not affected. An update stops the old
  replica before it starts the new one, because two at the same time do not know each other's
  sessions.
- **Renewal.** The agent uses the token during a whole turn. Before a turn, the server renews
  a token that would expire within the agent's time limit for a turn. Calls at the same
  time renew only once. If the service refuses, the user signs in again, and the page keeps the
  question that was typed (in the storage of that browser tab, until it is read back). If the
  service does not answer, the session stays.
- **End.** A session ends after `session.idle_minutes` without use, after
  `session.max_hours`, or on signing out, which revokes the refresh token.
- **Signing out ends only the chat's session** (wished for 2027-01-02; before, also the one at the sign-in
  service). Other pages use that one too, and people do not expect to lose it. The user arrives at a page that
  says so, and not at the sign-in, which would let them in again at once. It offers to sign out of the
  sign-in service as well, for a computer that others use. `sign_in.name` is what this page calls the service.
- **Test mode.** One fixed core token from the environment (`PG_RETRIEVE_TOKEN`) replaces the
  sign-in. The server refuses to start when both are configured, and the page says that it is
  in test mode. Every visitor then acts with that token's rights and sees the same
  conversations, so such a service must never be reachable by others. On a machine with several users
  the first address therefore carries a random key, shown once at the start and then kept in a
  cookie.

**Who may use it.** Two separate gates:

1. *May sign in:* a rule at the sign-in service, for example a required role given to a group.
   **Without it, any account that the service knows can sign in.**
2. *May read a collection:* a grant in the core. Where the token carries the role, the core can read
   it as a group, so that one group decides both. Without a grant a user can sign in, and the page
   says that there is nothing they may read, or lets them ask for access (3.4).

## 5. Calls between page and server

| Call | Purpose |
|---|---|
| `GET /` and static files | the page; `/static/brand/logo`, `icon` and `theme.css` are the instance's own (3) |
| `GET /auth/login`, `/auth/callback`; `POST /auth/logout` | sign-in |
| `GET /chat/session` | display name, agents, texts; 401 without a session |
| `GET /chat/conversations` | list, paged |
| `GET /chat/conversations/{id}/items` | open one |
| `POST` and `DELETE /chat/conversations/{id}` | rename, delete |
| `GET /chat/documents/{collection}/{doc_id}` | with `page`, the text of a page, for the source panel; without, what the panel needs besides: whether it has pages, its addresses and its reference |
| `GET /chat/collections` | the names of the collections the user may read, for the folders (3.3), with their number of documents and the types of their fields |
| `GET /chat/documents` | the document list (3.3), paged |
| `GET /chat/pictures/{collection}/{doc_id}` | a figure of the text (3.1): `link` as in the text, and `page` |
| `GET /chat/topics` | the topics file (3.2); 404 without topics |
| `GET` and `POST /chat/tokens`, `DELETE /chat/tokens/{id}` | personal tokens (7); 404 in test mode |
| `POST /chat/access-request` | ask for access (3.4): `institute` and `reason`; 404 unless configured, 409 for somebody who has access |
| `POST /chat/responses` | ask; the answer is a stream of events |
| `GET /health`, `/ready` | for the platform; both only say that the server runs, so that the page can still explain when the agent is down |

- The page's calls are below `/chat/`, not `/api/`, so that a deployment can offer the core's API
  on the same host, with a route per path (decided 2026-12-26). The chat uses `/`, `/auth/`,
  `/chat/` and `/static/`.
- Everything else is 404. The server does not forward unknown paths, headers or cookies.
- `GET /chat/documents` accepts the title, a folder, the configured filter fields (`kind=`, or
  `year.from=` and `year.to=`), the order, the cursor and a topic (3.2) only. The server builds the core's request from them, with the user's
  token; it passes on no filter that is not configured.
- `POST /chat/responses` accepts `model`, `input` and `conversation` only. The server sets
  `stream` and `store`.
- The agent's event stream is passed on as it arrives, including its comments every 15 seconds
  that keep a silent connection open.
- **Leaving the page stops the answer,** since the agent ends a turn whose reader is gone, also
  when the answer has not begun yet. What was written by then is in the conversation.
- Errors of the agent are shown in plain words, for example "another answer in this
  conversation is still being written".

## 6. Security of the page

Text from documents and from the model is untrusted: a document can contain instructions that
make the model write a harmful link.

- HTML in Markdown is not interpreted, and the result is sanitised as well.
- **No pictures from addresses in the text.** Loading one from a foreign address could carry conversation
  content away without a click. The source panel shows only the figures of 3.1, from the chat's own
  address; an answer shows none.
- Links only `http` and `https`, opened in a new tab without a referrer. Links that are not
  citations show their address, so that the user sees where they lead.
- A content security policy allows scripts, styles, fonts and connections from the chat's own
  address only, plus connections to the sites in `pdf_sites`. All libraries are served from
  there.
- The policy allows no WebAssembly. PDF.js therefore uses the JavaScript versions of its image
  decoders (CCITT, JBIG2, JPEG 2000), which are slower. Without them, scanned pages and letters
  of bitmap fonts stay blank, and no error is shown.
- Changing calls must come from the page itself (`Origin` is checked), in addition to the
  cookie's `SameSite`.
- Questions, answers and tokens are never logged.

## 7. Personal tokens

Users make tokens for their own MCP clients in the chat, as the core has no page. The server
lists, creates and revokes them through the core's `/v1/me/tokens` with the user's sign-in
token. Decided 2027-01-01. The page opens from the left side, next to signing out, or with `/tokens`.

- **Making one:** a name and how long it is valid. The core sets the limits for all ways to make a
  token: 90 days unless chosen otherwise, 365 at most (`auth.token_default_days` and
  `auth.token_max_days` there). The page offers 30, 90, 180 and 365 days; the core refuses what is
  too long, and the page shows its reason.
- **Read only:** the server always asks for a token that may only read, whatever the
  user's own rights are.
- **Shown once:** the new token is in the answer to the page, with a button to copy it. The
  page keeps it only until the window is closed, never in the storage of the browser. This is the one
  exception to "the browser never receives a token" (2); the tokens of the sign-in stay on the server.
  Answers about tokens are marked `no-store`.
- **What this costs:** a script smuggled into the page could make a token that is valid after the page
  is closed. It would only read, and the user sees it in the list and can revoke it. The content
  security policy keeps foreign scripts out, but would not stop one from taking the token along to
  another address.
- **The list** shows the valid tokens, also those made elsewhere: name, creation, expiry, last use, and
  whether one may do more than read. A button revokes, and asks first.
- **Not in test mode:** everybody there shares one token, so the page does not offer this.

### 7.1 Connected accounts (overall plan, not the first version)

Wish of the user (2026-12-24): services such as a preprint server can be plugged in, and users
can connect their own accounts. Most of this belongs to the agent; it is written down here
until it is in the agent's specification.

- **A service is plugged in by configuration,** as an MCP server of the agent (agent spec 5).
  What is new is a further kind of `auth`: the account of the user.
- **Two ways to connect:** signing in at the service (OAuth), or pasting a personal token made
  there. Services without accounts need neither.
- **The chat has a page "Connected services":** what is offered, what is connected, connect,
  disconnect, and which rights were given. Read-only rights are asked for where the service has
  them.
- **The agent keeps the tokens (proposed),** encrypted in its database with a key from a secret,
  because it makes the calls, also for clients other than this chat. They are never shown again,
  never given to the model, and deleted on disconnecting.
- **Each user sees only what their own account may see.** Results stay in that user's private
  conversations and are not added to a common collection.
- **An answer says which service was asked,** and a user can switch a service off.

**Confidential material** from a connected account is acceptable where the model runs inside the
institution (decided 2026-12-24). A deployment with a model elsewhere does
not offer such services.

**Decided 2026-12-24: not planned here.** This chat stays with the scientific use case and does not
become a general assistant for a user's mail, calendar and files. Where an institution has such an
assistant, a deployment can offer it our collections as a service. The points above are kept in
case a deployment needs them.

Consequences to accept knowingly: what is read with an account goes to the model endpoint and is
stored with the conversation, and a harmful text from one service could try to make the model
send private content to another. The agent's rules for external servers must therefore cover
results from connected accounts too, and tools stay read-only.

## 8. Technology (proposed)

- **Server:** Python 3.12, FastAPI, httpx, pydantic, uvicorn, and Authlib for OIDC. The same
  tools as agent and core, so that one person can maintain all three.
- **Page:** React with TypeScript, built with Vite, for easier maintenance as the page grows
  (decided 2026-12-26; decided 2027-01-01 to do it now and not after the first deployment).
  - The sources are in `web/`. The result is static files in `src/pg_retrieve_chat/static/`, which
    are not in the repository; the chat server serves them. Node is needed only to build: in CI, for a
    release and in a stage of the image.
  - Dependencies stay few: React, Vite, TypeScript with the types of React, and markdown-it, KaTeX,
    DOMPurify and PDF.js; no library for state and no large UI kit. Versions are exact, locked with
    their hashes, and at least two weeks old. Install scripts of packages do not run.
  - Text from documents and the model becomes page elements only in `web/src/render.ts`, after the
    cleaning of section 6, and never through `dangerouslySetInnerHTML`.
  - KaTeX does not know every command that papers use. `web/src/tex.ts` maps those of common packages
    (boxes, physics, siunitx, upright Greek letters) to what it has; a command of one paper or one
    experiment belongs to the conversion of the documents. An unknown command is shown in red.
  - The server and the rules in section 6 do not change. Nothing is put inline by the build, since
    the content security policy refuses it.
- **Not Open WebUI or a similar product** (decided earlier): it brings its own users,
  conversations and model handling, which the agent already covers.

## 9. Configuration, operation, tests

- One YAML file: address of the agent; `title`, `subtitle`, `logo`, `icon`, `color` (3), `question`, `intro`,
  `examples` and `notice`;
  `pdf_sites`, `library_access`; `documents.filters` and `documents.links` (3.3), `documents.pictures` (3.1); `topics.file` and `topics.field` (3.2); the sign-in service, client id and scopes; session times; `tracker.kind`, `tracker.url` and `tracker.project`, and `access_requests` with `intro`, `notice` and `instructions` (3.4). Secrets come from the
  environment: the client secret or the test token, and the token of the tracker. The server refuses unknown keys.
- One container of its own, one replica, no database, published like the agent's image. It runs
  under any user id with a read-only file system, and holds the page and its libraries.
  `scripts/test-image.sh` checks this; CI builds and checks the image. Only a version
  tag on `main` publishes it, as `ghcr.io/<owner>/pg-retrieve-chat:<version>`.
- Traces and metrics are not built and come after the first deployment (decided 2026-12-26): for a
  small group `/health`, `/ready` and the log are enough, and agent and core have their own
  telemetry. Then through OpenTelemetry like those two: traces continue into agent and core;
  metrics for sign-ins, open sessions, open streams and errors; ids and numbers only, and nothing
  is sent until an address is configured.
- **Tests:** the server against a stand-in for the agent and a test sign-in service with its own
  key; the page in a real browser (Playwright) against the same stand-ins, including harmful
  Markdown, cut streams and an expired session. No network.

## 10. Order of work

1. **Page and server in test mode:** list, ask, stream, steps, sources. Used locally, against a
   local agent. The look and the handling are judged here.
2. **Sign-in:** first a real token is looked at (11), then sessions, renewal and sign-out.
3. **Page moved to React, TypeScript and Vite** (8), with the same functions as before. No larger
   feature is added to the page before this.
4. **Tabs and commands** (3).
5. **Papers** (3.3): folders of collections and the document list.
6. **Personal tokens** (7). The core has all that is needed.
7. **Topic browser** (3.2), once there are topics to show: first the tree and the topic pages, then
   the graph.
8. Our collections as a service for other assistants (7.1).
9. Feedback and the rest of "Later".

The **first deployment,** for a small named group and with a required role at the sign-in service, does
not wait for 4 to 9. **Before a wider audience:** limits per user in the agent; for collections with
restricted texts, also the agent's output guard; a privacy notice, since conversations are stored.

## 11. Open points

**To decide**

1. Decided 2027-01-01: one application for the whole chain (4). To be looked at again if the agent or
   the core serves applications run by others, or if a sign-in service requires separate audiences.
2. Decided 2027-01-01: sessions in memory, one replica per instance (4). To be looked at again if one
   replica cannot carry the load, or if an instance must stay up during updates.
3. Decided 2026-12-26: the page moves to React, TypeScript and Vite. Decided 2027-01-01: now, not
   after the first deployment (8).
4. Who may use an instance: each deployment decides, with a group at the sign-in service.
5. How long conversations are kept: each deployment sets it in the agent
   (`conversations.retention_days`, proposed 90 days after the last turn) and names the same number
   in the chat's `notice`.

13. Decided 2027-01-01: without a taxonomy, a model proposes the tree once and people correct it
    (3.2). One named person per deployment maintains it.
14. Decided 2027-01-01: the graph (3.2) uses `d3-force` to place the nodes, with `d3-zoom` and what
    they need, not all of d3, drawn on a canvas. The policy in section 6 does not change.
15. Decided 2027-01-01: the topics file as in 3.2, and the tree is the first view.
16. Decided 2027-01-01: filter values come from the configuration (3.3). Counts per value from the
    core, for what a user may read, would also give the topics their numbers, but are a change in the
    core. To be looked at again if the lists become too long or change too often to keep by hand, or
    if users ask for numbers.

17. Decided 2027-01-01: the commands as in 3.
18. Decided 2027-01-01: a new personal token is shown once in the browser, and all that are made here may
    only read (7).

**To check with a real sign-in**

6. Checked 2026-12-24: `aud` of the access token is the chat's client, and the core accepts it (4).
7. Checked 2026-12-24: an access token lasts 20 minutes and can be renewed for about 8 hours (4).
   A deployment with other lifetimes checks again: an access token shorter than a turn would make
   late tool calls fail.
8. That the role is in the access token, and that a required role keeps others out.
9. Sign-out at the sign-in service, and the return address on the platform.

**To check on the platform**

10. That the route passes a stream on without collecting it, and how long it may last.

**To check for the source panel**

11. Which sites let other pages load their PDFs. arXiv does (2026-12-24); each
    deployment tests its own with a real file.
12. That a library proxy accepts DOI addresses, or needs the publisher's own address.
