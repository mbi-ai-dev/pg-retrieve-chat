import { useLayoutEffect, useRef } from "react";

/** Show page elements that render.ts has made and cleaned. */
export function Nodes({ nodes, as: Tag = "div" }: { nodes: Node[]; as?: "div" | "span" | "h2" }) {
  const box = useRef<HTMLElement>(null);
  useLayoutEffect(() => box.current?.replaceChildren(...nodes), [nodes]);
  return <Tag ref={box as React.RefObject<never>} />;
}
