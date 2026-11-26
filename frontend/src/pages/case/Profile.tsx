import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api, patch, put } from "../../api";
import { Badge, Button, Card, cx, ErrorNote, Field, InfoTip, Spinner, Tip } from "../../components/ui";
import { DEAL_STATUS, LIFECYCLE } from "../../lib";
import { useUser } from "../../user";

const STATUS_OPTS = [
  { v: "value", label: "Known", tip: "You know the value. Guides analysis; not evidence by itself." },
  { v: "unknown", label: "Unknown", tip: "Not known yet." },
  { v: "pending_customer", label: "Customer deciding", tip: "Depends on a customer decision: affected answers become 'Waiting on customer'." },
];

export default function Profile({ caseId, caseData }: { caseId: string; caseData: any }) {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["profile", caseId], queryFn: () => api(`/cases/${caseId}/profile`) });
  const [edits, setEdits] = useState<Record<string, { value: string; status: string }>>({});
  const save = useMutation({
    mutationFn: (fields: any) => put(`/cases/${caseId}/profile`, { fields, source: "form" }),
    onSuccess: () => { setEdits({}); qc.invalidateQueries({ queryKey: ["profile", caseId] }); qc.invalidateQueries({ queryKey: ["overview", caseId] }); },
  });
  const accept = useMutation({
    mutationFn: ({ key, value }: any) => put(`/cases/${caseId}/profile`, { fields: { [key]: { value, status: "value" } }, source: "suggested" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["profile", caseId] }); qc.invalidateQueries({ queryKey: ["overview", caseId] }); },
  });

  return (
    <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
      <Card title="Deployment profile" help="What we're offering this customer. Changing scope here (e.g. synthetic → real data) re-runs the analysis and shows which requirements changed. Suggestions come from the analysed sources; you decide whether to accept them.">
        {isLoading ? <Spinner /> : (
          <div className="space-y-4">
            {data.map((f: any) => {
              const cur = edits[f.key] || { value: f.value, status: f.status };
              const upd = (p: any) => setEdits({ ...edits, [f.key]: { ...cur, ...p } });
              return (
                <div key={f.key} className="space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="label mb-0">{f.label} <InfoTip content={f.help} />{f.source === "suggested" && <Badge tone="indigo" tip="Accepted from a document suggestion">from sources</Badge>}</span>
                    <div className="flex overflow-hidden rounded-md ring-1 ring-slate-300">
                      {STATUS_OPTS.map((o) => (
                        <Tip key={o.v} content={o.tip}>
                          <button type="button" onClick={() => upd({ status: o.v })}
                            className={cx("focus-ring px-2.5 py-1 text-xs", cur.status === o.v ? "bg-indigo-600 text-white" : "bg-white text-slate-600 hover:bg-slate-50")}>{o.label}</button>
                        </Tip>
                      ))}
                    </div>
                  </div>
                  <input className="input" value={cur.value} placeholder={cur.status === "unknown" ? "Unknown" : f.help} onChange={(e) => upd({ value: e.target.value })} />
                  {f.suggestion && (
                    <div className="flex flex-wrap items-center gap-2 rounded-md bg-indigo-50 px-2.5 py-1.5 text-xs text-indigo-800">
                      <Sparkles className="h-3.5 w-3.5" /> Sources say: <b>{f.suggestion.value}</b>
                      <Badge tone={f.suggestion.state === "SUPPORTED" ? "green" : "teal"}>{f.suggestion.state === "SUPPORTED" ? "verified" : "unverified"}</Badge>
                      <Button size="sm" className="ml-auto" onClick={() => accept.mutate({ key: f.key, value: f.suggestion.value })} loading={accept.isPending}>Accept</Button>
                    </div>
                  )}
                </div>
              );
            })}
            <ErrorNote error={save.error} />
            <Button variant="primary" disabled={!Object.keys(edits).length} loading={save.isPending} onClick={() => save.mutate(edits)}>Save & re-analyse</Button>
          </div>
        )}
      </Card>
      <Settings caseId={caseId} c={caseData} />
    </div>
  );
}

function Settings({ caseId, c }: { caseId: string; c: any }) {
  const qc = useQueryClient();
  const { isAdmin, users } = useUser();
  const [f, setF] = useState<any>({});
  useEffect(() => setF({ target_date: c.target_date || "", deal_status: c.deal_status, lifecycle: c.lifecycle, lead_user_id: c.lead?.id }), [c]);
  const m = useMutation({
    mutationFn: (body: any) => patch(`/cases/${caseId}`, body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["overview", caseId] }); qc.invalidateQueries({ queryKey: ["cases"] }); },
  });
  const locked = c.lifecycle === "final_approved";
  return (
    <Card title="Deal settings">
      <div className="space-y-4">
        <Field label="Target date" help="Evidence expiring before this date becomes a blocker. Changing it re-runs the analysis.">
          <div className="flex gap-2">
            <input type="date" className="input" value={f.target_date || ""} onChange={(e) => setF({ ...f, target_date: e.target.value })} />
            <Button size="sm" onClick={() => m.mutate({ target_date: f.target_date })} disabled={f.target_date === (c.target_date || "")}>Save</Button>
          </div>
        </Field>
        <Field label="Deal status" help="'At risk' is also computed automatically from blockers and the target date.">
          <select className="input" value={f.deal_status} onChange={(e) => { setF({ ...f, deal_status: e.target.value }); m.mutate({ deal_status: e.target.value }); }}>
            {Object.entries(DEAL_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
        </Field>
        <Field label="Lifecycle" help="'Completed' reopens automatically if the customer sends new requirements. 'Final approved' locks the deal; later requests become obligations.">
          <select className="input" disabled={locked} value={f.lifecycle} onChange={(e) => {
            if (e.target.value === "final_approved" && !confirm("Final approval locks the deal and can't be undone. Continue?")) return;
            setF({ ...f, lifecycle: e.target.value }); m.mutate({ lifecycle: e.target.value });
          }}>
            {Object.entries(LIFECYCLE).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
        </Field>
        <Field label="Lead" help={isAdmin ? "Admins can reassign the lead. Logged in the audit trail." : "Only admins can change the lead."}>
          <select className="input" disabled={!isAdmin} value={f.lead_user_id || ""} onChange={(e) => { setF({ ...f, lead_user_id: Number(e.target.value) }); m.mutate({ lead_user_id: Number(e.target.value) }); }}>
            {users.map((u) => <option key={u.id} value={u.id}>{u.name} — {u.title}</option>)}
          </select>
        </Field>
        <ErrorNote error={m.error} />
      </div>
    </Card>
  );
}
