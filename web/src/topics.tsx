// The Topics tab: a tree, a page for each topic with its papers, and the graph (docs/spec.md 3.2).
import { useEffect, useMemo, useRef, useState } from "react";
import * as api from "./api";
import type { Collection, Filter, Listed, Topic } from "./api";
import { Graph } from "./graph";
import { Nodes } from "./nodes";
import { Documents, Field } from "./papers";
import { topicsHash, type TopicsPlace } from "./place";
import { render } from "./render";
import { Tree, type Node } from "./tree";

export interface Topical {
  all: Topic[];
  by: Map<string, Topic>;
  children: (id: string) => Topic[];
  /** From the top down to the topic itself. */
  way: (id: string) => Topic[];
  /** Links go both ways, also where the file names one side only. */
  related: (id: string) => Topic[];
}

function topical(all: Topic[]): Topical {
  const by = new Map(all.map((t) => [t.id, t]));
  const children = Map.groupBy(all, (t) => t.parent ?? "");
  const way = (id: string): Topic[] => {
    const topic = by.get(id);
    return topic ? [...way(topic.parent ?? ""), topic] : [];
  };
  return {
    all, by, way,
    children: (id) => children.get(id) ?? [],
    related: (id) => all.filter((t) => t.related?.includes(id) || by.get(id)?.related?.includes(t.id)),
  };
}

/** The topics, loaded when the tab is first opened. */
export function useTopics(active: boolean): Topical | null {
  const [topics, setTopics] = useState<Topical | null>(null);
  const asked = useRef(false);
  useEffect(() => {
    if (!active || asked.current) return;
    asked.current = true;
    api.topics().then((all) => setTopics(topical(all)), (error: unknown) => {
      asked.current = false; // again when the tab is opened the next time
      throw error; // said by the page, like other calls
    });
  }, [active]);
  return topics;
}

const ALL = "All topics";

export function TopicTree({ topics, place, chosen }: { topics: Topical; place: TopicsPlace; chosen: () => void }) {
  const nodes = useMemo(() => {
    const node = (t: Topic): Node => ({ key: t.id, name: t.title, children: topics.children(t.id).map(node) });
    return [{ key: "", name: ALL, children: topics.children("").map(node) }];
  }, [topics]);
  const above = new Set(["", ...topics.way(place.topic).map((t) => t.id)]);
  return <Tree nodes={nodes} here={place.topic} above={(id) => above.has(id)} chosen={chosen}
    href={(topic) => topicsHash({ ...place, topic, find: place.graph ? place.find : "" })} />;
}

const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

interface Shown {
  topics: Topical; field: string; collections: Collection[]; filters: Filter[]; place: TopicsPlace;
  open: (document: Listed) => void; current: string | null;
}

export function Topics({ shown, ...props }: Shown & { shown: boolean }) {
  const { topics, place } = props;
  const hits = useMemo(() => {
    const words = plain(place.find).split(/\s+/).filter(Boolean);
    return words.length ? topics.all.filter((t) => words.every((w) => plain(t.title).includes(w))) : null;
  }, [topics, place.find]);
  const none = hits?.length === 0 && <p role="status">No topic has this name.</p>;
  const finder = (
    <form className="finder" onSubmit={(e) => e.preventDefault()}>
      <Field label="Find a topic" value={place.find} change={(find) => location.replace(topicsHash({ ...place, find }))} />
      <div className="tabs" role="navigation" aria-label="Show the topics as">
        <a href={topicsHash({ ...place, graph: false })} aria-current={place.graph ? undefined : "true"}>Tree</a>
        <a href={topicsHash({ ...place, graph: true })} aria-current={place.graph ? "true" : undefined}>Graph</a>
      </div>
    </form>
  );
  if (!place.graph)
    return (
      <div>
        {finder}
        {none}
        {hits ? (
          <ul className="wrap found">
            {hits.map((t) => (
              <li key={t.id}><a href={topicsHash({ ...place, topic: t.id, find: "" })}>
                <span>{t.title}</span>
                {t.parent && <small>{topics.way(t.parent).map((p) => p.title).join(" › ")}</small>}
              </a></li>
            ))}
          </ul>
        ) : <TopicPage {...props} />}
      </div>
    );
  return (
    <>
      {finder}
      {none}
      <div className="split">
        <Graph topics={topics} selected={place.topic} marked={hits} shown={shown}
          choose={(topic) => { location.hash = topicsHash({ ...place, topic }); }} />
        {place.topic && <div className="beside"><TopicPage {...props} /></div>}
      </div>
    </>
  );
}

function TopicPage({ topics, field, collections, filters, place, open, current }: Shown) {
  const { topic: id, wanted } = place;
  const topic = topics.by.get(id);
  const to = (topic: string) => topicsHash({ ...place, topic });
  const inside = useMemo(() => collections.filter((c) => c.fields[field]), [collections, field]);
  const others = useMemo(() => filters.filter((f) => f.field !== field), [filters, field]);
  const links = (found: Topic[]) => (
    <ul className="inner">{found.map((t) => <li key={t.id}><a href={to(t.id)}>{t.title}</a></li>)}</ul>
  );
  const way = topics.way(id), below = topics.children(id), related = topics.related(id);
  return (
    <div className="wrap papers">
      <nav className="path" aria-label="Topic">
        {id && <span><a href={to("")}>{ALL}</a> › </span>}
        {way.slice(0, -1).map((t) => <span key={t.id}><a href={to(t.id)}>{t.title}</a> › </span>)}
        <h2>{topic ? topic.title : id ? "There is no such topic" : ALL}</h2>
      </nav>
      {topic?.description && <p className="about-topic">{topic.description}</p>}
      {topic?.page && <Longer key={id} page={topic.page} />}
      {topic && below.length > 0 && <h3>Subtopics</h3>}
      {(topic || !id) && below.length > 0 && links(below)}
      {topic && related.length > 0 && <><h3>Related</h3>{links(related)}</>}
      {topic && <h3>Papers</h3>}
      {topic && (inside.length ? (
        <Documents within={{ topic: id }} collections={inside} filters={others} wanted={wanted}
          address={(wanted) => topicsHash({ ...place, wanted })} open={open} current={current} />
      ) : <p>There are no papers here that you may read.</p>)}
    </div>
  );
}

/** The text of the document that describes the topic, if the user may read it. */
function Longer({ page: { collection, doc_id } }: { page: NonNullable<Topic["page"]> }) {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    let current = true;
    api.about(collection, doc_id).then((found) => { if (current) setText(found.text); }, () => {}); // does without
    return () => { current = false; };
  }, [collection, doc_id]);
  const nodes = useMemo(() => (text ? [render(text.replace(/^---\n.*?\n---\n/s, ""))] : null), [text]);
  return nodes && <details className="about-topic" open><summary>Description</summary><Nodes nodes={nodes} /></details>;
}
