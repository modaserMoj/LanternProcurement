import { ReactNode } from "react";

/** Tiny, safe Markdown subset for model replies: paragraphs, headings, bullet/numbered lists,
 *  **bold**, *italic*, `code`, and citation tags like [c12] / [s34] / [Q-012].
 *  Builds React elements only (no HTML injection). */
export default function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  const lines = (text || "").replace(/\r/g, "").split("\n");
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];

  const flushPara = () => {
    if (para.length) {
      blocks.push(<p key={blocks.length} className="leading-relaxed">{inline(para.join(" "))}</p>);
      para = [];
    }
  };
  const flushList = () => {
    if (list) {
      const items = list.items.map((it, i) => <li key={i} className="leading-relaxed">{inline(it)}</li>);
      blocks.push(list.ordered
        ? <ol key={blocks.length} className="list-decimal space-y-1 pl-5">{items}</ol>
        : <ul key={blocks.length} className="list-disc space-y-1 pl-5">{items}</ul>);
      list = null;
    }
  };

  for (const raw of lines) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    const heading = line.match(/^\s*#{1,6}\s+(.*)$/);
    if (!line.trim()) {
      flushPara();
      flushList();
    } else if (heading) {
      flushPara();
      flushList();
      blocks.push(<p key={blocks.length} className="font-semibold text-slate-900">{inline(heading[1])}</p>);
    } else if (bullet || numbered) {
      flushPara();
      const ordered = !!numbered && !bullet;
      if (!list || list.ordered !== ordered) {
        flushList();
        list = { ordered, items: [] };
      }
      list.items.push((bullet || numbered)![1]);
    } else if (list && /^\s{2,}/.test(raw)) {
      list.items[list.items.length - 1] += " " + line.trim(); // continuation of a list item
    } else {
      flushList();
      // A line that is entirely bold reads as a mini-heading.
      const soloBold = line.trim().match(/^\*\*(.+)\*\*:?$/);
      if (soloBold) {
        flushPara();
        blocks.push(<p key={blocks.length} className="mt-1 font-semibold text-slate-900">{inline(soloBold[1])}</p>);
      } else {
        para.push(line.trim());
      }
    }
  }
  flushPara();
  flushList();
  return <div className="space-y-2">{blocks}</div>;
}

const TOKEN = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[(?:c|s)\d+\]|\[Q-\d+\])/g;

function inline(s: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  TOKEN.lastIndex = 0;
  while ((m = TOKEN.exec(s))) {
    if (m.index > last) out.push(s.slice(last, m.index));
    const t = m[0];
    const k = out.length;
    if (t.startsWith("**")) out.push(<strong key={k} className="font-semibold">{t.slice(2, -2)}</strong>);
    else if (t.startsWith("`")) out.push(<code key={k} className="rounded bg-white/70 px-1 font-mono text-[0.85em]">{t.slice(1, -1)}</code>);
    else if (t.startsWith("[")) {
      const id = t.slice(1, -1);
      const what = id.startsWith("c") ? "Claim" : id.startsWith("s") ? "Source passage" : "Requirement";
      out.push(
        <span key={k} title={`${what} ${id}`} className="mx-0.5 inline-block rounded bg-indigo-100 px-1 font-mono text-[0.75em] text-indigo-700 align-baseline">
          {id}
        </span>,
      );
    } else out.push(<em key={k}>{t.slice(1, -1)}</em>);
    last = m.index + t.length;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}
