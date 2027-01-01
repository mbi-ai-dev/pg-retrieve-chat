// Personal tokens for other programs (docs/spec.md 7).
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import * as api from "./api";
import type { Token } from "./api";

const DAYS = [30, 90, 180, 365];
const day = (time: string) => new Date(time).toLocaleDateString(undefined, { dateStyle: "medium" });

/** A window over the page. A new token is only in its memory and gone when it closes. */
export function Tokens({ close, confirm, failed }: {
  close: () => void;
  confirm: (text: string, ok: string) => Promise<string | null>;
  /** Told of a call that failed; true when the page deals with it. */
  failed: (error: unknown) => boolean;
}) {
  const box = useRef<HTMLDialogElement>(null);
  const [tokens, setTokens] = useState<Token[] | null>(null);
  const [made, setMade] = useState<{ label: string; token: string } | null>(null);
  const [label, setLabel] = useState("");
  const [days, setDays] = useState(90);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");

  useLayoutEffect(() => { if (!box.current?.open) box.current?.showModal(); }, []);

  const attempt = useCallback(async (what: () => Promise<void>) => {
    setSaid("");
    setBusy(true);
    try { await what(); } catch (error) {
      if (!failed(error)) setSaid(error instanceof Error ? error.message : "This did not work.");
    } finally { setBusy(false); }
  }, [failed]);
  const load = useCallback(async () => setTokens(await api.tokens()), []);
  useEffect(() => void attempt(load), [attempt, load]);

  const create = () => attempt(async () => {
    const name = label.trim();
    const { token } = await api.createToken(name, days);
    setMade({ label: name, token });
    setLabel("");
    await load();
  });
  const revoke = async (token: Token) => {
    if ((await confirm(`Revoke “${token.label}”? Programs that use it lose access at once.`, "Revoke")) === null) return;
    await attempt(async () => {
      await api.revokeToken(token.id);
      await load();
    });
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(made?.token ?? "");
      setSaid("Copied.");
    } catch { setSaid("The browser did not allow copying. Select the token and copy it by hand."); }
  };

  return (
    <dialog id="tokens" aria-labelledby="tokens-title" ref={box} onClose={(e) => { if (e.target === box.current) close(); }}>
      <div className="head"><h2 id="tokens-title">Personal tokens</h2>
        <button type="button" aria-label="Close" onClick={() => box.current?.close()}>✕</button></div>
      <p>With a token, another program can search and read in your name what you may read. It can change nothing. Keep it like a password.</p>
      {made && (
        <div className="made">
          <p><b>The token “{made.label}” is ready. Copy it now: it is not shown again.</b></p>
          <div><input id="new-token" aria-label="New token" readOnly value={made.token} autoComplete="off" spellCheck={false}
            onFocus={(e) => e.target.select()} />
            <button type="button" className="go" onClick={() => void copy()}>Copy</button></div>
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); if (label.trim() && !busy) void create(); }}>
        <label>Name<input id="token-name" value={label} maxLength={100} placeholder="For example: notebook"
          onChange={(e) => setLabel(e.target.value)} /></label>
        <label>Valid for
          <select id="token-days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {DAYS.map((d) => <option key={d} value={d}>{d} days</option>)}
          </select></label>
        <button className="go" id="token-create" disabled={busy || !label.trim()}>Create</button>
      </form>
      <p role="status" className="said">{said}</p>
      {tokens?.length === 0 && <p>You have no valid tokens.</p>}
      <ul>
        {tokens?.map((t) => (
          <li key={t.id}>
            <div><b>{t.label}</b>
              <small>Created {day(t.created_at)} · valid until {day(t.expires_at)} · {t.last_used_at ? `last used ${day(t.last_used_at)}` : "never used"}{!t.read_only && " · not limited to reading"}</small></div>
            <button type="button" className="act" disabled={busy} aria-label={`Revoke ${t.label}`} onClick={() => void revoke(t)}>Revoke</button>
          </li>
        ))}
      </ul>
    </dialog>
  );
}
