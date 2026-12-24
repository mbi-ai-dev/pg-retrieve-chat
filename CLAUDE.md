# CLAUDE.md — pg-retrieve-chat

The chat page on top of `pg-retrieve-agent`. Design: `docs/spec.md` (a draft; section 11 lists
the open points). Look and handling: `mockup/index.html`.

- **Spec first.** Update `docs/spec.md` before implementing. Ask when it is ambiguous.
- **This repository is public:** no host names, credentials, internal documents or corpus text.
- **Nothing site-specific in code.** Names, addresses and libraries' proxies are configuration.
- **Tokens never reach the browser,** a log or a trace.
- **Text from documents and the model is untrusted** (spec 6). Loosening the content security
  policy or the cleaning in `render.js` needs a decision.
- **No logic about answers here;** it belongs to the agent.
- **The page has no build step.** Libraries in `static/vendor` are unchanged copies of versions at
  least two weeks old, checked against the registry's hashes and listed in its README.
- Ask before adding a dependency. Conventional commit messages.
- Checks: `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `uv run pytest`.
