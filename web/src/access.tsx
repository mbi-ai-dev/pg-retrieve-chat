// For a user who is signed in but may not read anything (docs/spec.md 3.4).
import { useState } from "react";
import * as api from "./api";
import type { Access } from "./api";

export function AccessWindow({ access, title }: { access: Access; title: string }) {
  const [since, setSince] = useState(access.since);
  const [institute, setInstitute] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");

  const send = async () => {
    setBusy(true);
    setFailed("");
    try { setSince((await api.requestAccess(institute.trim(), reason.trim())).since); } catch (error) {
      if (error instanceof api.CallError && error.code === "signed_out") location.href = "/auth/login";
      else setFailed(error instanceof Error ? error.message : "This did not work.");
    } finally { setBusy(false); }
  };
  const signOut = async () => {
    try { location.href = (await api.signOut()).address; } catch { setFailed("Signing out did not work."); }
  };

  return (
    <main id="access">
      <div>
        <p className="name">{title}</p>
        <h1>{since ? "Your request was sent" : "Request access"}</h1>
        <p>You are signed in as <b>{access.name}</b>{access.email && ` (${access.email})`}.</p>
        {since ? (
          <p>It was sent on {new Date(since).toLocaleDateString(undefined, { dateStyle: "long" })} and has to be confirmed by a
            person. When you have been given access, sign out and in again.</p>
        ) : <>
          <p>{access.intro}</p>
          <form onSubmit={(e) => { e.preventDefault(); if (reason.trim() && !busy) void send(); }}>
            <label>Institute (optional)
              <input id="institute" autoComplete="organization" maxLength={200} value={institute} onChange={(e) => setInstitute(e.target.value)} /></label>
            <label>What would you like to use it for?
              <textarea id="reason" required maxLength={2000} rows={4} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
            <p className="notice">Your name, email address and account name are sent with it. {access.notice}</p>
            <button className="go" id="request" disabled={busy || !reason.trim()}>Request access</button>
          </form>
        </>}
        <p role="alert" className="failed">{failed}</p>
        <p><button type="button" id="sign-out" onClick={() => void signOut()}>Sign out</button></p>
      </div>
    </main>
  );
}
