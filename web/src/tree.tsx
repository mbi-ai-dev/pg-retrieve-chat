// A tree of links on the left side: the folders of the papers, and the topics.
import { useEffect, useState } from "react";

export interface Node { key: string; name: string; count?: number; children: Node[] }

interface Shown {
  /** The selected node, and those above it, which are opened. */
  here: string; above: (key: string) => boolean;
  href: (key: string) => string; chosen: () => void;
}

export function Tree({ nodes, ...shown }: { nodes: Node[] } & Shown) {
  return <ul className="folders">{nodes.map((n) => <Branch key={n.key} node={n} {...shown} />)}</ul>;
}

function Branch({ node, ...shown }: { node: Node } & Shown) {
  const here = node.key === shown.here;
  const above = shown.above(node.key);
  const [open, setOpen] = useState(above);
  useEffect(() => { if (above) setOpen(true); }, [above, shown.here]);
  const more = node.children.length > 0;
  return (
    <li>
      <div className={here ? "on" : ""}>
        {more && node.key ? (
          <button type="button" className="twist" aria-expanded={open}
            aria-label={`${open ? "Close" : "Open"} ${node.name}`} onClick={() => setOpen(!open)}>{open ? "▾" : "▸"}</button>
        ) : <span className="twist" />}
        <a href={shown.href(node.key)} aria-current={here ? "page" : undefined} onClick={shown.chosen}>
          <span>{node.name}</span>{node.count !== undefined && <small>{node.count}</small>}
        </a>
      </div>
      {more && open && <ul>{node.children.map((n) => <Branch key={n.key} node={n} {...shown} />)}</ul>}
    </li>
  );
}
