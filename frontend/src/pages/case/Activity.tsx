import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { api } from "../../api";
import { Badge, Card, Empty, ErrorNote, Spinner, StateBadge, Tip } from "../../components/ui";
import { fmtDateTime } from "../../lib";

const ACTIONS: Record<string, string> = {
  case_created: "created the deal",
  lead_reassigned: "reassigned the lead",
  answer_approved: "approved an answer",
  answer_edited: "edited an answer",
  outbox_approved: "approved a message",
  outbox_sent: "marked a message as sent",
  tags_overridden: "corrected a source's classification",
  profile_changed: "changed the deal profile",
  track_stage_set: "set a track stage",
  track_stage_reverted: "track stage reverted (new requirements)",
  lifecycle_changed: "changed the deal lifecycle",
  lifecycle_reverted: "deal reopened (new requirements)",
  deal_status_changed: "changed the deal status",
  target_date_changed: "changed the target date",
  owner_assigned: "assigned a topic owner for this deal",
  document_promoted: "promoted a source's company-wide facts to the company library",
  track_stage_from_customer: "track stage set from the customer's message",
  directory_changed: "changed someone's expertise areas",
};

export default function Activity({ caseId }: { caseId: string }) {
  const { data, isLoading, error } = useQuery({ queryKey: ["runs", caseId], queryFn: () => api(`/cases/${caseId}/runs`) });
  if (isLoading) return <Spinner />;
  return (
    <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
      <Card title="Analysis runs" help="Every upload, paste, correction or settings change triggers a run. Each run shows what changed and what it cost in AI calls (cached calls are free and identical)." bodyClass="p-0">
        <ErrorNote error={error} />
        {!data?.runs?.length ? <Empty>No runs yet.</Empty> : (
          <ul className="divide-y divide-slate-100">
            {data.runs.map((r: any) => (
              <li key={r.id} className="px-4 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-medium">{r.trigger}</span>
                  <Badge tone={r.status === "done" ? "green" : r.status === "failed" ? "red" : "indigo"} tip={r.error || undefined}>{r.status}</Badge>
                </div>
                <p className="mt-0.5 text-xs text-slate-500">
                  {fmtDateTime(r.started_at)}{r.triggered_by ? ` · ${r.triggered_by}` : ""}
                  {r.llm?.calls > 0 && (
                    <Tip content={`${r.llm.tokens_in.toLocaleString()} tokens in (${(r.llm.prompt_cached_tokens || 0).toLocaleString()} served from the provider's prompt cache) / ${r.llm.tokens_out.toLocaleString()} out. Cached calls reuse a stored answer and cost nothing.`}>
                      <span className="underline decoration-dotted"> · {r.llm.calls} AI calls ({r.llm.cached} cached){r.llm.cost_usd ? ` · $${r.llm.cost_usd.toFixed(3)}` : ""}</span>
                    </Tip>
                  )}
                  {r.extraction && Object.keys(r.extraction).length > 0 && (
                    <> · {Object.entries(r.extraction).map(([k, v]) => `${v} ${k.replace(/_/g, " ")}`).join(", ")}</>
                  )}
                </p>
                {r.diff?.changes?.length > 0 && (
                  <details className="mt-1.5">
                    <summary className="cursor-pointer text-xs text-indigo-600">{r.diff.changes.length} requirement change(s)</summary>
                    <ul className="mt-1 space-y-1">
                      {r.diff.changes.slice(0, 40).map((c: any) => (
                        <li key={c.requirement_id} className="flex flex-wrap items-center gap-1.5 text-xs">
                          <span className="font-mono text-slate-500">{c.external_id.startsWith("ASK-") ? "Ask" : c.external_id}</span>
                          {c.from ? <StateBadge state={c.from} /> : <Badge tone="indigo">new</Badge>}
                          <ArrowRight className="h-3 w-3 text-slate-400" /> <StateBadge state={c.to} />
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
                {r.status === "failed" && <p className="mt-1 line-clamp-3 text-xs text-rose-600">{r.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Audit log" help="Who approved, sent or changed what. Approvals by an admin on someone else's deal are marked 'on behalf of lead'." bodyClass="p-0">
        {!data?.audit?.length ? <Empty>Nothing yet.</Empty> : (
          <ul className="divide-y divide-slate-100">
            {data.audit.map((a: any) => (
              <li key={a.id} className="px-4 py-2.5 text-sm">
                <b>{a.user || "System"}</b> {ACTIONS[a.action] || a.action}
                {a.details?.note && <span className="text-slate-500"> ({a.details.note})</span>}
                {a.details?.field && <span className="text-slate-500"> · {a.details.field}</span>}
                {a.details?.topic && <span className="text-slate-500"> · {a.details.topic}</span>}
                {a.details?.reason && <span className="text-slate-500"> · {a.details.reason}</span>}
                <div className="text-xs text-slate-400">{fmtDateTime(a.at)}</div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
