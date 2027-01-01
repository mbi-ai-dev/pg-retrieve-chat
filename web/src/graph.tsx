// The topics as a graph on a canvas (docs/spec.md 3.2). It shows nothing that the tree does not.
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from "d3-force";
import { select } from "d3-selection";
import { zoom, zoomIdentity, type ZoomTransform } from "d3-zoom";
import { useEffect, useMemo, useRef } from "react";
import type { Topic } from "./api";
import type { Topical } from "./topics";

interface Dot extends SimulationNodeDatum { topic: Topic; r: number; lines: string[]; x: number; y: number }
interface Line { source: Dot; target: Dot; tree: boolean }

/** A name in lines of about 18 letters. */
function wrapped(title: string): string[] {
  const lines = [""];
  for (const word of title.split(/\s+/)) {
    const last = lines.at(-1)!;
    if (last && last.length + word.length > 17) lines.push(word);
    else lines[lines.length - 1] = last ? `${last} ${word}` : word;
  }
  return lines.length > 3 ? [...lines.slice(0, 2), `${lines[2]} …`] : lines;
}

/** The places of the topics: the same for the same file, since nothing in it is random. */
function placed({ all, way }: Topical): { dots: Dot[]; lines: Line[] } {
  const dots: Dot[] = all.map((topic, i) => {
    const angle = i * 2.4, far = 30 * Math.sqrt(i);
    return { topic, r: [16, 10][way(topic.id).length - 1] ?? 7, lines: wrapped(topic.title), x: far * Math.cos(angle), y: far * Math.sin(angle) };
  });
  const at = new Map(dots.map((d) => [d.topic.id, d]));
  const lines: Line[] = [];
  for (const d of dots) {
    const parent = d.topic.parent && at.get(d.topic.parent);
    if (parent) lines.push({ source: parent, target: d, tree: true });
    for (const id of d.topic.related ?? []) {
      const other = at.get(id)!;
      if (!lines.some((l) => !l.tree && l.source === other && l.target === d)) lines.push({ source: d, target: other, tree: false });
    }
  }
  forceSimulation(dots)
    .force("lines", forceLink<Dot, Line>(lines).distance((l) => (l.tree ? 90 : 170)).strength((l) => (l.tree ? 0.8 : 0.05)))
    .force("apart", forceManyBody().strength(-320))
    .force("labels", forceCollide<Dot>((d) => d.r + 14 + 3 * Math.max(...d.lines.map((l) => l.length))).iterations(3))
    .force("x", forceX(0).strength(0.05)).force("y", forceY(0).strength(0.08))
    .stop().tick(300);
  return { dots, lines };
}

export function Graph({ topics, selected, marked, shown, choose }: {
  topics: Topical; selected: string; marked: Topic[] | null; shown: boolean; choose: (id: string) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const made = useMemo(() => placed(topics), [topics]);
  const latest = useRef({ selected, marked, choose });
  latest.current = { selected, marked, choose };
  const use = useRef({ draw: () => {}, by: (_: number) => {}, fit: () => {} });

  useEffect(() => {
    const at = canvas.current!;
    const pen = at.getContext("2d")!;
    const { dots, lines } = made;
    let view: ZoomTransform = zoomIdentity, width = 0, height = 0, moved = false, waiting = 0;
    let names: { d: Dot; left: number; right: number; top: number; bottom: number }[] = []; // as written

    const paint = () => {
      waiting = 0;
      const { selected, marked } = latest.current;
      const style = getComputedStyle(at);
      const [ink, ground, act, soft, mark] = [style.color, style.backgroundColor, style.borderTopColor, style.borderRightColor, style.borderBottomColor];
      const hits = marked && new Set(marked.map((t) => t.id));
      const near = new Set(lines.filter((l) => [l.source, l.target].some((d) => d.topic.id === selected)).flatMap((l) => [l.source, l.target]));
      const dim = (d: Dot) => (hits ? !hits.has(d.topic.id) : near.size > 0 && !near.has(d) && d.topic.id !== selected);
      const scale = devicePixelRatio || 1;
      pen.setTransform(scale, 0, 0, scale, 0, 0);
      pen.clearRect(0, 0, width, height);
      pen.translate(view.x, view.y);
      pen.scale(view.k, view.k);
      for (const l of lines) {
        // the links across the tree would cover it, so they are drawn for the selected topic only
        if (!l.tree && l.source.topic.id !== selected && l.target.topic.id !== selected) continue;
        pen.globalAlpha = dim(l.source) || dim(l.target) ? 0.25 : 0.8;
        pen.setLineDash(l.tree ? [] : [5, 5]);
        pen.strokeStyle = l.tree ? soft : act;
        pen.lineWidth = l.tree ? 1.5 : 1.2;
        pen.beginPath();
        pen.moveTo(l.source.x, l.source.y);
        pen.lineTo(l.target.x, l.target.y);
        pen.stroke();
      }
      pen.setLineDash([]);
      pen.setTransform(scale, 0, 0, scale, 0, 0); // from here in points of the screen, so that names stay readable
      const size = (d: Dot) => Math.max(d.r * Math.min(view.k, 1.4), d.r > 15 ? 8 : 4);
      const on = (d: Dot) => d.topic.id === selected;
      for (const d of dots) {
        const [x, y] = view.apply([d.x, d.y]);
        pen.globalAlpha = dim(d) ? 0.45 : 1;
        pen.beginPath();
        pen.arc(x, y, size(d), 0, 7);
        pen.fillStyle = hits?.has(d.topic.id) ? mark : on(d) || d.r > 15 ? act : ground;
        pen.fill();
        pen.lineWidth = on(d) ? 4 : 2;
        pen.strokeStyle = on(d) ? ink : act;
        pen.stroke();
      }
      // Names that would cover each other: the more important one is written, the others when there is room.
      const weight = (d: Dot) => (on(d) ? 400 : 0) + (hits?.has(d.topic.id) ? 200 : 0) + (!hits && near.has(d) ? 100 : 0) + d.r;
      pen.textAlign = "center";
      pen.textBaseline = "top";
      pen.lineJoin = "round";
      names = [];
      for (const d of [...dots].sort((a, b) => weight(b) - weight(a))) {
        const [x, y] = view.apply([d.x, d.y]);
        const strong = d.r > 15 || on(d);
        pen.font = `${strong ? 600 : 400} ${strong ? 14 : 12.5}px system-ui, "Segoe UI", Roboto, sans-serif`;
        const half = Math.max(...d.lines.map((l) => pen.measureText(l).width)) / 2;
        const top = y + size(d) + 4;
        const box = { d, left: x - half, right: x + half, top, bottom: top + 15 * d.lines.length };
        if (names.some((n) => n.left < box.right + 4 && box.left < n.right + 4 && n.top < box.bottom && box.top < n.bottom)) continue;
        names.push(box);
        pen.globalAlpha = dim(d) ? 0.6 : 1;
        pen.lineWidth = 4;
        pen.strokeStyle = ground;
        pen.fillStyle = ink;
        d.lines.forEach((text, i) => {
          pen.strokeText(text, x, top + i * 15);
          pen.fillText(text, x, top + i * 15);
        });
      }
      pen.globalAlpha = 1;
    };
    const draw = () => { waiting ||= requestAnimationFrame(paint); };

    const hand = select(at);
    const behaviour = zoom<HTMLCanvasElement, unknown>().scaleExtent([0.1, 4]).on("zoom", (e: { transform: ZoomTransform; sourceEvent: unknown }) => {
      view = e.transform;
      moved ||= Boolean(e.sourceEvent);
      draw();
    });
    hand.call(behaviour).on("dblclick.zoom", null);
    const fit = () => {
      if (!width || !height) return;
      const [left, right] = [Math.min(...dots.map((d) => d.x)), Math.max(...dots.map((d) => d.x))];
      const [top, bottom] = [Math.min(...dots.map((d) => d.y)), Math.max(...dots.map((d) => d.y))];
      const above = 80, below = 50; // for the search field, and the names under the last topics
      const room = Math.max(height - above - below, 60);
      const k = Math.min(1.4, (width - 130) / (right - left || 1), room / (bottom - top || 1));
      moved = false;
      behaviour.transform(hand, zoomIdentity.translate(width / 2, above + room / 2).scale(k).translate(-(left + right) / 2, -(top + bottom) / 2));
    };
    use.current = { draw, fit, by: (k) => { moved = true; behaviour.scaleBy(hand, k); } };

    const under = ({ offsetX: x, offsetY: y }: MouseEvent) => {
      const far = (d: Dot) => { const [dx, dy] = view.apply([d.x, d.y]); return Math.hypot(dx - x, dy - y); };
      const near = dots.reduce((a, b) => (far(b) < far(a) ? b : a));
      if (far(near) < Math.max(near.r * view.k, 8) + 6) return near;
      return names.find((n) => n.left < x && x < n.right && n.top < y && y < n.bottom)?.d;
    };
    const move = (e: MouseEvent) => {
      const dot = under(e);
      at.style.cursor = dot ? "pointer" : "grab";
      at.title = dot?.topic.title ?? "";
    };
    const click = (e: MouseEvent) => { // not after moving the view: d3-zoom keeps that click back
      const dot = under(e);
      if (dot) latest.current.choose(dot.topic.id);
    };
    at.addEventListener("mousemove", move);
    at.addEventListener("click", click);
    const resized = new ResizeObserver(() => {
      const scale = devicePixelRatio || 1;
      [width, height] = [at.clientWidth, at.clientHeight];
      [at.width, at.height] = [width * scale, height * scale];
      if (!moved) fit();
      draw();
    });
    resized.observe(at);
    const dark = matchMedia("(prefers-color-scheme: dark)");
    dark.addEventListener("change", draw);
    return () => {
      cancelAnimationFrame(waiting);
      resized.disconnect();
      dark.removeEventListener("change", draw);
      at.removeEventListener("mousemove", move);
      at.removeEventListener("click", click);
      hand.on(".zoom", null);
    };
  }, [made]);
  useEffect(() => use.current.draw(), [selected, marked, shown]);

  return (
    <>
      <canvas ref={canvas} role="img" aria-label="Graph of the topics. The tree shows the same topics as a list." />
      <div className="zoom">
        <button type="button" aria-label="Smaller" title="Smaller" onClick={() => use.current.by(1 / 1.4)}>−</button>
        <button type="button" aria-label="Larger" title="Larger" onClick={() => use.current.by(1.4)}>+</button>
        <button type="button" onClick={() => use.current.fit()}>Show all</button>
      </div>
    </>
  );
}
