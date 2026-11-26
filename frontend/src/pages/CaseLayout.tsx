import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CalendarClock, Loader2, MessageCircleQuestion, RefreshCw, User } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, post } from "../api";
import { Badge, Button, ErrorNote, Spinner, Tabs } from "../components/ui";
import { DEAL_STATUS, fmtDate, LIFECYCLE } from "../lib";
import Activity from "./case/Activity";
import AskDrawer from "./case/AskDrawer";
import Outbox from "./case/Outbox";
import Overview from "./case/Overview";
import Profile from "./case/Profile";
import Requirements from "./case/Requirements";
import Sources from "./case/Sources";

const TABS = [
  { key: "", label: "Overview", tip: "The five questions: what's required, known, unresolved, blocking, and what to do next." },
  { key: "requirements", label: "Requirements", tip: "Every customer requirement with its computed state, sources and draft answer." },
  { key: "sources", label: "Sources", tip: "Upload files or paste updates. Check and correct how each source was classified." },
  { key: "outbox", label: "Outbox", tip: "Drafted messages to colleagues and the customer. You approve and send them." },
  { key: "activity", label: "Activity", tip: "Each analysis run, what changed, and who did what." },
  { key: "profile", label: "Profile & settings", tip: "Deployment profile, customer decisions, target date, status and lead." },
];

export function useCase(id: string) {
  return useQuery({
    queryKey: ["overview", id],
    queryFn: () => api(`/cases/${id}/overview`),
    refetchInterval: (q) => ((q.state.data as any)?.active_run ? 1500 : false),
  });
}

export default function CaseLayout() {
  const { id = "" } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [ask, setAsk] = useState(false);
  const { data, isLoading, error } = useCase(id);
  const wasRunning = useRef(false);

  // When an analysis run finishes, refresh everything on the page.
  useEffect(() => {
    const running = !!data?.active_run;
    if (wasRunning.current && !running) {
      qc.invalidateQueries({ predicate: (q) => ["requirements", "documents", "outbox", "runs", "profile", "req", "cases", "queue"].includes(q.queryKey[0] as string) });
    }
    wasRunning.current = running;
  }, [data?.active_run, qc]);

  if (isLoading) return <Spinner />;
  if (error) return <ErrorNote error={error} />;
  const c = data.case;
  const st = DEAL_STATUS[c.deal_status] || DEAL_STATUS.active;
  const sub = loc.pathname.split(`/deals/${id}`)[1]?.replace(/^\//, "").split("/")[0] || "";

  return (
    <div className="mx-auto max-w-7xl">
      <Link to="/" className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-700">
        <ArrowLeft className="h-4 w-4" /> Deals
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="truncate text-xl font-semibold text-slate-900">{c.customer_name}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-500">
            <span>{c.service}</span>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-600">
            <Badge tone={st.tone} tip={st.help}>{st.label}</Badge>
            <Badge tone="indigo" tip={LIFECYCLE[c.lifecycle]?.help}>{LIFECYCLE[c.lifecycle]?.label}</Badge>
            <span className="flex items-center gap-1"><User className="h-3.5 w-3.5" /> Lead: <b>{c.lead?.name}</b></span>
            <span className="flex items-center gap-1">
              <CalendarClock className="h-3.5 w-3.5" /> Target {fmtDate(c.target_date)}
              {c.days_left !== null && c.days_left !== undefined && (
                <b className={c.days_left < 0 ? "text-rose-600" : c.days_left < 14 ? "text-amber-600" : ""}>
                  {c.days_left < 0 ? ` · ${-c.days_left}d overdue` : ` · ${c.days_left}d left`}
                </b>
              )}
            </span>
          </div>
        </div>
        <div className="flex gap-2">
          <Button
            size="sm"
            icon={<RefreshCw className="h-3.5 w-3.5" />}
            tip="Re-run the analysis on the current sources (e.g. after time passes, so expiry checks update). Cached AI calls make this cheap."
            onClick={() => post(`/cases/${id}/recompute`).then(() => qc.invalidateQueries({ queryKey: ["overview", id] }))}
            disabled={!!data.active_run}
          >
            Re-analyse
          </Button>
          <Button size="sm" variant="primary" icon={<MessageCircleQuestion className="h-3.5 w-3.5" />} onClick={() => setAsk(true)}
            tip="Ask a question about this deal. The assistant looks things up with read-only tools and cites its sources.">
            Ask the deal
          </Button>
        </div>
      </div>

      {data.active_run && (
        <div className="mt-4 flex items-start gap-2 rounded-md border border-indigo-200 bg-indigo-50 px-3 py-2 text-sm text-indigo-800">
          <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin" />
          <div>
            <b>Analysing:</b> {data.active_run.trigger}
            <div className="text-xs text-indigo-600">{data.active_run.progress?.split("\n").pop() || "Queued"}</div>
          </div>
        </div>
      )}
      {data.run?.status === "done" && data.run?.error && <ErrorNote error={data.run.error} />}

      <div className="mt-4 border-b border-slate-200">
        <Tabs tabs={TABS} value={sub} onChange={(k) => nav(`/deals/${id}${k ? `/${k}` : ""}`)} />
      </div>
      <div className="pt-5">
        <Routes>
          <Route index element={<Overview data={data} caseId={id} />} />
          <Route path="requirements" element={<Requirements caseId={id} />} />
          <Route path="sources" element={<Sources caseId={id} />} />
          <Route path="outbox" element={<Outbox caseId={id} />} />
          <Route path="activity" element={<Activity caseId={id} />} />
          <Route path="profile" element={<Profile caseId={id} caseData={c} />} />
        </Routes>
      </div>
      <AskDrawer open={ask} onClose={() => setAsk(false)} caseId={id} />
    </div>
  );
}
