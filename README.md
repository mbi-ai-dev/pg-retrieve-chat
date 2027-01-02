# pg-retrieve-chat

The chat page on top of [pg-retrieve-agent](https://github.com/mbi-ai-dev/pg-retrieve-agent):
ask questions about a document collection, watch the answer appear, and check every source as
text or in the original PDF, at the cited page.

**State:** in development, not deployed yet. The design is in `docs/spec.md`, a clickable mock-up
in `mockup/index.html`.

## Run it locally

In test mode everybody who has the start address acts with the rights of one token. Never make
such a service reachable by others.

It needs a running pg-retrieve (0.4 or later) and pg-retrieve-agent (0.1.0rc2 or later).

```yaml
# chat.yaml
server: {host: 127.0.0.1, port: 8082}
agent: {url: "http://127.0.0.1:8081"}
core: {url: "http://127.0.0.1:8080"}
page:
  title: Research chat
  subtitle: Answers from our papers   # optional, like the next two
  logo: logo.svg                      # SVG, PNG or WebP, relative to this file; shown on dark
  icon: icon.svg                      # for the browser tab
  color: "#307bbf"                    # optional: list, buttons and links in shades of it
  examples: ["What was measured?"]
pdf_sites: ["https://arxiv.org/pdf/"]
documents:                            # optional: the Papers tab
  links: ["{url}"]                    # as citations.links of the agent
  pictures: /pictures                 # optional: folder with the figures that the texts refer to
  filters:                            # fields of the profiles in pg-retrieve; everybody sees the values
    - {field: year, label: Year}
    - {field: kind, label: Kind, values: [note, thesis]}
topics:                               # optional: the Topics tab
  file: topics.json                   # the tree, relative to this file; its format: docs/spec.md 3.2
  field: topics                       # the field of the documents that holds the ids of their topics
```

```sh
export PG_RETRIEVE_CHAT_CONFIG=chat.yaml PG_RETRIEVE_TOKEN=...   # a token that may only read
uv run pg-retrieve-chat serve                                    # prints the address to open
```

From a checkout, build the page first (Development).

## Sign-in

With OIDC everybody acts with their own account. Register `<public_url>/auth/callback` as return
address of a confidential client, and list the client in the `audiences` of pg-retrieve.

```yaml
server: {public_url: "https://chat.example.org"}
sign_in: {issuer: "https://id.example.org/realms/main", client_id: chat}
turn_seconds: 300   # at least the agent's limit for a turn
```

The client secret comes from `PG_RETRIEVE_CHAT_CLIENT_SECRET`; `PG_RETRIEVE_TOKEN` must not be set.
Sessions are kept in memory: run one replica only. Who may sign in is decided at the sign-in
service, who may read what in pg-retrieve.

Signing out ends the chat's own session. The page after it offers to sign out of the sign-in service too, under
the name in `sign_in.name`; for that, register `<public_url>/auth/signed-out` as an address to return to.

### Requests for access

Somebody who may sign in but not read anything can ask for access. The request becomes an issue
in a project at GitLab (there confidential) or GitHub:

```yaml
tracker: {kind: gitlab, url: "https://gitlab.example.org", project: "group/chat-requests"}
access_requests:
  notice: "The request is kept in the operator's issue tracker. Three administrators can read it."
  instructions: "Add the person to the group chat-users."   # for those who decide
```

Use a private project that holds nothing but issues, since they contain names and email addresses. Its token
goes into `PG_RETRIEVE_CHAT_TRACKER_TOKEN`:

- **GitLab:** a project access token with the scope `api`.
- **GitHub:** `kind: github` and `url: "https://api.github.com"`; a fine-grained token for this one repository
  with read and write access to issues.

Granting access remains a step by hand.

## Container

```sh
podman build -t pg-retrieve-chat .
scripts/test-image.sh pg-retrieve-chat   # smoke test, needs no other service
```

The image listens on port 8080 unless the configuration says otherwise. Mount the configuration,
name it in `PG_RETRIEVE_CHAT_CONFIG`, and probe `/health` and `/ready`. Releases publish it as
`ghcr.io/mbi-ai-dev/pg-retrieve-chat:<version>`; so far there are only release candidates.

## Development

`uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `uv run pytest`. The tests of
the page need a browser: `uv run playwright install chromium-headless-shell`.

The page is written in React and TypeScript in `web/`. Build it with Node 22.13 or later, before the
first start and after each change; it goes to `src/pg_retrieve_chat/static`, which git ignores:

```sh
cd web && npm ci && npm run build
```

### Releases

On a clean, current `main` whose CI has passed:

```sh
uv run cz bump --prerelease rc     # or without it: version, CHANGELOG.md, commit and tag
git push --atomic origin main "$(git describe --tags --exact-match)"
```

The tag starts the release workflow, which publishes the GitHub release and the image.
