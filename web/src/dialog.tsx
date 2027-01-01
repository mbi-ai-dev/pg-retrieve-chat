import { useLayoutEffect, useRef, useState } from "react";

export interface Question {
  text: string;
  ok: string;
  /** The name to change, when one is asked for. */
  value?: string;
  /** Called once: the name, or "" for a plain yes; null means no. */
  done: (answer: string | null) => void;
}

/** Ask to confirm, or for a name. */
export function Dialog({ question }: { question: Question }) {
  const box = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(question.value ?? "");
  const named = question.value !== undefined;
  useLayoutEffect(() => {
    if (!box.current?.open) box.current?.showModal();
    input.current?.select();
  }, []);
  const closed = () => {
    const yes = box.current?.returnValue === "ok";
    question.done(!yes ? null : named ? value.trim() || null : "");
  };
  return (
    <dialog id="dialog" ref={box} onClose={closed}>
      <form method="dialog">
        <p id="dialog-text">{question.text}</p>
        {named && (
          <input id="dialog-input" aria-label="Name" maxLength={200} ref={input} value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
              e.preventDefault();
              box.current?.close("ok");
            }} />
        )}
        <div>
          <button value="">Cancel</button>
          <button className="go" id="dialog-ok" value="ok">{question.ok}</button>
        </div>
      </form>
    </dialog>
  );
}
