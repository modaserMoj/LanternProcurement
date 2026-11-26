import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Download, Pencil, Send } from "lucide-react";
import { useState } from "react";
import { api, download, patch, post } from "../../api";
import { Badge, Button, Card, Empty, ErrorNote, InfoTip, Spinner, Tip } from "../../components/ui";
import { fmtDate, fmtDateTime, OUTBOX_INFO } from "../../lib";

const GROUPS = [
  { key: "draft", label: "Drafts", help: "Written by the system from the current analysis. Edit if needed, then approve." },
  { key: "approved", label: "Approved — ready to send", help: "Copy or export, send it yourself (email, Slack, portal), then mark as sent." },
  { key: "sent", label: "Sent — waiting for reply", help: "A reply-by date is set from the recipient's typical response time. Paste replies on the Sources tab; matching asks close automatically." },
  { key: "answered", label: "Answered", help: "The asked topics were resolved, or the recipient replied on them." },
  { key: "resolved", label: "No longer needed", help: "Approved but never sent, and everything it asked for was resolved in the meantime. Kept for the record; don't send it." },
];

export default function Outbox({ caseId }: { caseId: string }) {
  const { data, isLoading, error } = useQuery({ queryKey: ["outbox", caseId], queryFn: () => api(`/cases/${caseId}/outbox`) });
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-sm text-slate-600">
          Nothing is sent automatically. You review, send it yourself, and mark it sent.
          <InfoTip content="Anything that reaches the customer can't be taken back, so a person is always the one who sends. Approval is blocked if an answer package contains unapproved answers." />
        </p>
        <Button size="sm" icon={<Download className="h-3.5 w-3.5" />} onClick={() => download(`/cases/${caseId}/export`, "responses.csv")}
          tip="All requirements in the customer's requested format (answer, evidence, owner, assumptions). Only approved answers are filled in.">
          Export questionnaire
        </Button>
      </div>
      <ErrorNote error={error} />
      {isLoading ? <Spinner /> : !data?.length ? <Empty>No messages yet. They appear after the first analysis.</Empty> : (
        GROUPS.map((g) => {
          const items = data.filter((o: any) => o.status === g.key);
          if (!items.length) return null;
          return (
            <section key={g.key}>
              <h2 className="label">{g.label} ({items.length}) <InfoTip content={g.help} /></h2>
              {g.key === "answered" || g.key === "resolved" ? (
                <details className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm">
                  <summary className="cursor-pointer text-slate-600">Show {items.length} message(s)</summary>
                  <div className="mt-3 grid gap-4 opacity-75 lg:grid-cols-2">{items.map((o: any) => <Item key={o.id} o={o} caseId={caseId} />)}</div>
                </details>
              ) : (
                <div className="grid gap-4 lg:grid-cols-2">{items.map((o: any) => <Item key={o.id} o={o} caseId={caseId} />)}</div>
              )}
            </section>
          );
        })
      )}
    </div>
  );
}

function Item({ o, caseId }: { o: any; caseId: string }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [body, setBody] = useState(o.body);
  const [subject, setSubject] = useState(o.subject);
  const [copied, setCopied] = useState(false);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["outbox", caseId] });
    qc.invalidateQueries({ queryKey: ["overview", caseId] });
    qc.invalidateQueries({ queryKey: ["queue"] });
  };
  const approve = useMutation({ mutationFn: () => post(`/outbox/${o.id}/approve`), onSuccess: refresh });
  const sent = useMutation({ mutationFn: () => post(`/outbox/${o.id}/sent`), onSuccess: refresh });
  const save = useMutation({ mutationFn: () => patch(`/outbox/${o.id}`, { subject, body }), onSuccess: () => { setEditing(false); refresh(); } });
  const info = OUTBOX_INFO[o.kind];

  return (
    <Card
      title={<span className="flex flex-wrap items-center gap-2"><Badge tone="indigo" tip={info?.help}>{info?.label}</Badge><span className="font-normal">to <b>{o.recipient}</b></span></span>}
      actions={<span className="text-xs text-slate-400">{fmtDateTime(o.created_at)}</span>}
    >
      {editing ? (
        <div className="space-y-2">
          <input className="input" value={subject} onChange={(e) => setSubject(e.target.value)} />
          <textarea className="input min-h-[180px] font-mono text-xs" value={body} onChange={(e) => setBody(e.target.value)} />
        </div>
      ) : (
        <>
          <p className="text-sm font-medium">{o.subject}</p>
          <pre className="mt-2 max-h-64 overflow-y-auto whitespace-pre-wrap rounded-md bg-slate-50 p-3 font-sans text-sm text-slate-700">{o.body}</pre>
        </>
      )}
      {o.kind === "internal_ask" && o.items?.length > 0 && (
        <details className="mt-2 text-xs text-slate-500">
          <summary className="cursor-pointer">Why these questions ({o.items.length})</summary>
          <ul className="mt-1 space-y-1">
            {o.items.map((it: any, i: number) => (
              <li key={i}>• <b>{it.label}</b> ({it.state?.toLowerCase()}): unblocks {it.unblocks?.join(", ")}</li>
            ))}
          </ul>
        </details>
      )}
      {o.status === "sent" && <p className="mt-2 text-xs text-slate-500">Sent {fmtDateTime(o.sent_at)} · reply expected by <b>{fmtDate(o.expected_reply_by)}</b></p>}
      <ErrorNote error={approve.error || sent.error || save.error} />
      <div className="mt-3 flex flex-wrap gap-2">
        {o.status === "draft" && (editing ? (
          <>
            <Button size="sm" variant="primary" onClick={() => save.mutate()} loading={save.isPending}>Save</Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
          </>
        ) : (
          <>
            <Button size="sm" variant="primary" icon={<Check className="h-3.5 w-3.5" />} onClick={() => approve.mutate()} loading={approve.isPending}
              tip={o.kind === "answer_package" ? "Contains only answers you've already approved. Approve the cover note to send the package." : "Approve this message for sending."}>Approve</Button>
            <Button size="sm" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setEditing(true)}>Edit</Button>
          </>
        ))}
        {(o.status === "approved" || o.status === "sent") && (
          <Button size="sm" icon={<Copy className="h-3.5 w-3.5" />} tip="Copy subject and body to paste into email or Slack"
            onClick={() => navigator.clipboard.writeText(`${o.subject}\n\n${o.body}`).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); })}>
            {copied ? "Copied" : "Copy"}
          </Button>
        )}
        {o.kind === "answer_package" && o.status !== "draft" && (
          <Button size="sm" icon={<Download className="h-3.5 w-3.5" />} onClick={() => download(`/outbox/${o.id}/export`, "answers.csv")} tip="CSV in the customer's format">Export</Button>
        )}
        {o.status === "approved" && (
          <Tip content="Only after you've actually sent it. Starts the reply clock.">
            <span><Button size="sm" icon={<Send className="h-3.5 w-3.5" />} onClick={() => sent.mutate()} loading={sent.isPending}>Mark as sent</Button></span>
          </Tip>
        )}
      </div>
    </Card>
  );
}
