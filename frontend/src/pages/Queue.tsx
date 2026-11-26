import { useQuery } from "@tanstack/react-query";
import { Clock, FileCheck2, Send } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, Card, Empty, ErrorNote, InfoTip, Spinner } from "../components/ui";
import { fmtDate, OUTBOX_INFO } from "../lib";
import { useUser } from "../user";

export default function Queue() {
  const { user, isAdmin } = useUser();
  const [all, setAll] = useState(false);
  const { data, isLoading, error } = useQuery({
    queryKey: ["queue", user?.id, all],
    queryFn: () => api(`/queue${all ? "?all_leads=true" : ""}`),
    enabled: !!user,
  });

  return (
    <div className="mx-auto max-w-5xl space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-semibold text-slate-900">
            My queue
            <InfoTip content="Everything waiting on you as a deal lead: draft answers to approve, messages to approve and send, and follow-ups that are overdue." />
          </h1>
          <p className="text-sm text-slate-500">{all ? "All leads' deals" : "Deals you lead"}</p>
        </div>
        {isAdmin && (
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} className="h-4 w-4 rounded border-slate-300" />
            Show all leads
            <InfoTip content="Admin view: see every lead's queue, e.g. to cover for someone who's away or spot a backlog." />
          </label>
        )}
      </div>
      <ErrorNote error={error} />
      {isLoading ? (
        <Spinner />
      ) : (
        <>
          {data?.overdue?.length > 0 && (
            <Card title={<><Clock className="h-4 w-4 text-rose-600" /> Overdue follow-ups</>} help="Sent items with no reply by the expected date (based on the recipient's typical response time).">
              <ul className="divide-y divide-slate-100">
                {data.overdue.map((o: any) => (
                  <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                    <span>
                      <b>{o.recipient}</b> · {o.subject} <span className="text-slate-500">({o.customer})</span>
                    </span>
                    <span className="text-xs text-rose-600">expected {fmtDate(o.expected_reply_by)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <Card title={<><FileCheck2 className="h-4 w-4 text-indigo-600" /> Answers to review ({data?.answers?.length || 0})</>}
            help="Draft answers written only from admissible sources. Open one to check its sources and approve it.">
            {!data?.answers?.length ? (
              <Empty>No answers waiting for approval.</Empty>
            ) : (
              <ul className="divide-y divide-slate-100">
                {data.answers.map((a: any) => (
                  <li key={a.answer_id} className="py-2.5">
                    <Link to={`/deals/${a.case_id}/requirements?open=${a.requirement_id}`} className="focus-ring block rounded hover:bg-slate-50">
                      <div className="flex flex-wrap items-center gap-2 text-sm">
                        <span className="font-mono text-xs text-slate-500">{a.external_id.startsWith("ASK-") ? "Ask" : a.external_id}</span>
                        <span className="min-w-0 flex-1 truncate">{a.text}</span>
                        {a.status === "stale" && <Badge tone="orange" tip="New information changed the sources since this was approved. Review again.">Needs re-review</Badge>}
                        <span className="text-xs text-slate-500">{a.customer}{all && ` · ${a.lead}`}</span>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title={<><Send className="h-4 w-4 text-indigo-600" /> Messages to send ({data?.outbox?.length || 0})</>}
            help="Drafted asks and customer messages. Approve, copy and send them yourself, then mark them as sent.">
            {!data?.outbox?.length ? (
              <Empty>Nothing to send.</Empty>
            ) : (
              <ul className="divide-y divide-slate-100">
                {data.outbox.map((o: any) => (
                  <li key={o.id} className="py-2.5">
                    <Link to={`/deals/${o.case_id}/outbox`} className="focus-ring flex flex-wrap items-center gap-2 rounded text-sm hover:bg-slate-50">
                      <Badge tone="indigo" tip={OUTBOX_INFO[o.kind]?.help}>{OUTBOX_INFO[o.kind]?.label}</Badge>
                      <span>to <b>{o.recipient}</b></span>
                      <span className="min-w-0 flex-1 truncate text-slate-600">{o.subject}</span>
                      <Badge tone={o.status === "approved" ? "green" : "slate"}>{o.status}</Badge>
                      <span className="text-xs text-slate-500">{o.customer}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
