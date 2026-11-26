import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CalendarClock, Plus, User } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, Button, Empty, ErrorNote, InfoTip, ProgressBar, Spinner, Tip } from "../components/ui";
import { BAR, DEAL_STATUS, fmtDate, LIFECYCLE, STATE_INFO, STATE_ORDER } from "../lib";
import { useUser } from "../user";

export default function Cases() {
  const { user, users, isAdmin } = useUser();
  const [leadId, setLeadId] = useState<string>("");
  const { data, isLoading, error } = useQuery({
    queryKey: ["cases", user?.id, leadId],
    queryFn: () => api(`/cases${leadId ? `?lead_id=${leadId}` : ""}`),
    enabled: !!user,
    refetchInterval: (q) => ((q.state.data as any[])?.some((c) => c.active_run) ? 2000 : false),
  });

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-semibold text-slate-900">
            Deals
            <InfoTip content="Each deal is one customer's vendor-onboarding review of Lantern. Open a deal to see what is required, known, unresolved, blocking and next." />
          </h1>
          <p className="text-sm text-slate-500">{isAdmin ? "All deals (admin view)" : "Deals you lead"}</p>
        </div>
        <div className="flex items-center gap-2">
          {isAdmin && (
            <Tip content="Filter deals by lead">
              <select className="input w-auto py-1.5" value={leadId} onChange={(e) => setLeadId(e.target.value)}>
                <option value="">All leads</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name}
                  </option>
                ))}
              </select>
            </Tip>
          )}
          {isAdmin && (
            <Link to="/new">
              <Button variant="primary" icon={<Plus className="h-4 w-4" />} tip="Create a deal and assign its lead (admins only).">
                New deal
              </Button>
            </Link>
          )}
        </div>
      </div>

      <ErrorNote error={error} />
      {isLoading ? (
        <Spinner />
      ) : !data?.length ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white p-10">
          <Empty>
            {isAdmin ? "No deals yet. Create one with “New deal”." : "You don't lead any deals yet. An admin assigns leads when creating a deal."}
          </Empty>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {data.map((c: any) => (
            <DealCard key={c.id} c={c} />
          ))}
        </div>
      )}
    </div>
  );
}

function DealCard({ c }: { c: any }) {
  const st = DEAL_STATUS[c.deal_status] || DEAL_STATUS.active;
  const counts = c.counts || {};
  const parts = STATE_ORDER.map((s) => ({ value: counts[s] || 0, className: BAR[STATE_INFO[s].tone], label: STATE_INFO[s].label }));
  const ready = (counts.SUPPORTED || 0) + (counts.SUPPORTED_UNVERIFIED || 0);
  return (
    <Link to={`/deals/${c.id}`} className="focus-ring block rounded-lg border border-slate-200 bg-white p-4 shadow-sm transition hover:border-indigo-300 hover:shadow">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate font-semibold text-slate-900">{c.customer_name}</h3>
          <p className="truncate text-xs text-slate-500">
            {c.industry} · {c.jurisdiction} · {c.engagement_type}
          </p>
        </div>
        <div className="flex shrink-0 gap-1.5">
          <Badge tone={st.tone} tip={st.help}>
            {st.label}
          </Badge>
          {c.lifecycle !== "in_progress" && <Badge tone="indigo" tip={LIFECYCLE[c.lifecycle]?.help}>{LIFECYCLE[c.lifecycle]?.label}</Badge>}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
        <span className="flex items-center gap-1">
          <User className="h-3.5 w-3.5" /> Lead: {c.lead?.name}
        </span>
        <Tip content="Target date from the deal form. Days left are counted from today.">
          <span className="flex items-center gap-1">
            <CalendarClock className="h-3.5 w-3.5" /> {fmtDate(c.target_date)}
            {c.days_left !== null && c.days_left !== undefined && (
              <span className={c.days_left < 0 ? "font-medium text-rose-600" : ""}>
                ({c.days_left < 0 ? `${-c.days_left}d overdue` : `${c.days_left}d left`})
              </span>
            )}
          </span>
        </Tip>
      </div>
      <div className="mt-3">
        <div className="mb-1 flex justify-between text-xs text-slate-500">
          <span>
            {ready} of {c.total} requirements answerable now
          </span>
          <span>{c.documents} sources</span>
        </div>
        <ProgressBar parts={parts} total={c.total} />
      </div>
      {c.active_run ? (
        <p className="mt-3 text-xs text-indigo-600">Analysing… {c.active_run.progress?.split("\n").pop()}</p>
      ) : c.top_blocker ? (
        <p className="mt-3 flex items-start gap-1.5 text-xs text-rose-700">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span className="line-clamp-2">
            <b>{c.top_blocker.label}:</b> {c.top_blocker.blocker}
            {c.blocker_count > 1 && <span className="text-slate-500"> (+{c.blocker_count - 1} more)</span>}
          </span>
        </p>
      ) : c.total === 0 ? (
        <p className="mt-3 text-xs text-slate-500">No sources analysed yet. Open the deal and upload its files.</p>
      ) : null}
    </Link>
  );
}
