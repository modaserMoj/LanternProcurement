import { useMutation } from "@tanstack/react-query";
import { Send, Wrench } from "lucide-react";
import { useState } from "react";
import { post } from "../../api";
import Markdown from "../../components/Markdown";
import { Button, Drawer, ErrorNote } from "../../components/ui";

const EXAMPLES = [
  "What's blocking the Privacy review?",
  "Why isn't Q-012 answered with OpenAI + Anthropic?",
  "What do we need from Anthony, and what does it unblock?",
];

export default function AskDrawer({ open, onClose, caseId }: { open: boolean; onClose: () => void; caseId: string }) {
  const [q, setQ] = useState("");
  const [msgs, setMsgs] = useState<{ role: string; content: string; trace?: any[] }[]>([]);
  const m = useMutation({
    mutationFn: (question: string) =>
      post(`/cases/${caseId}/ask`, { question, history: msgs.map(({ role, content }) => ({ role, content })) }),
    onSuccess: (r: any, question) => setMsgs((x) => [...x, { role: "user", content: question }, { role: "assistant", content: r.answer, trace: r.trace }]),
  });
  const ask = (text: string) => {
    if (!text.trim()) return;
    m.mutate(text);
    setQ("");
  };
  return (
    <Drawer open={open} onClose={onClose} title="Ask the deal">
      <div className="flex h-full flex-col">
        <p className="mb-3 text-xs text-slate-500">
          Answers come from this deal's analysed data via read-only lookups, with citations like [c12] (claim) or [Q-012]. It can explain, but it can't change anything.
        </p>
        <div className="flex-1 space-y-3">
          {!msgs.length && (
            <div className="space-y-2">
              {EXAMPLES.map((e) => (
                <button key={e} onClick={() => ask(e)} className="focus-ring block w-full rounded-md border border-slate-200 px-3 py-2 text-left text-sm text-slate-600 hover:bg-slate-50">{e}</button>
              ))}
            </div>
          )}
          {msgs.map((x, i) => (
            <div key={i} className={x.role === "user" ? "ml-8 rounded-lg bg-indigo-600 px-3 py-2 text-sm text-white" : "mr-4 rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-800"}>
              {x.role === "user" ? <p className="whitespace-pre-wrap">{x.content}</p> : <Markdown text={x.content} />}
              {x.trace?.length ? (
                <details className="mt-1 text-xs text-slate-500">
                  <summary className="flex cursor-pointer items-center gap-1"><Wrench className="h-3 w-3" /> {x.trace.length} lookup(s)</summary>
                  <ul>{x.trace.map((t, j) => <li key={j}>{t.tool}({JSON.stringify(t.args)})</li>)}</ul>
                </details>
              ) : null}
            </div>
          ))}
          {m.isPending && <p className="text-xs text-slate-500">Looking it up…</p>}
          <ErrorNote error={m.error} />
        </div>
        <form className="sticky bottom-0 mt-4 flex gap-2 bg-white pt-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
          <input className="input" placeholder="Ask about this deal…" value={q} onChange={(e) => setQ(e.target.value)} />
          <Button variant="primary" type="submit" icon={<Send className="h-4 w-4" />} loading={m.isPending} aria-label="Send" />
        </form>
      </div>
    </Drawer>
  );
}
