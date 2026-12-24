# pg-retrieve-chat

The chat page on top of [pg-retrieve-agent](https://github.com/mbi-ai-dev/pg-retrieve-agent):
ask questions about a document collection, watch the answer appear, and check every source as
text or in the original PDF, at the cited page.

**State:** first local version. Sign-in is not built yet, so it runs only in test mode, in which
everybody who has the start address acts with the rights of one token. The design is in
`docs/spec.md`, a clickable mock-up in `mockup/index.html`.

## Run it locally

It needs a running pg-retrieve (0.4 or later) and pg-retrieve-agent (0.1.0rc2 or later).

```yaml
# chat.yaml
server: {host: 127.0.0.1, port: 8082}
agent: {url: "http://127.0.0.1:8081"}
core: {url: "http://127.0.0.1:8080"}
page:
  title: Research chat
  examples: ["What was measured?"]
pdf_sites: ["https://arxiv.org/pdf/"]
```

```sh
export PG_RETRIEVE_CHAT_CONFIG=chat.yaml PG_RETRIEVE_TOKEN=...   # a token that may only read
uv run pg-retrieve-chat serve                                    # prints the address to open
```

## Development

`uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `uv run pytest`. The tests of
the page need a browser: `uv run playwright install chromium-headless-shell`. The page has no
build step; its libraries are in `src/pg_retrieve_chat/static/vendor`.
