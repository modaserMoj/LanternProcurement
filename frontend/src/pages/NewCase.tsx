import { useMutation, useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, post } from "../api";
import { Button, Card, cx, ErrorNote, Field, Tip } from "../components/ui";
import { useUser } from "../user";

const STATUS_OPTS = [
  { v: "value", label: "Known", tip: "You know the value. It guides the analysis but is not evidence by itself." },
  { v: "unknown", label: "Unknown", tip: "Not known yet — the system will look for it in the sources." },
  { v: "pending_customer", label: "Customer deciding", tip: "Depends on a customer decision. Affected answers become conditional." },
];

export default function NewCase() {
  const { isAdmin, users } = useUser();
  const nav = useNavigate();
  const { data: meta } = useQuery({ queryKey: ["meta"], queryFn: () => api("/meta") });
  const [f, setF] = useState<any>({
    customer_name: "", aliases: "", industry: "", jurisdiction: "", service: "", engagement_type: "pilot",
    target_date: "", lead_user_id: "", contact_name: "", contact_role: "", notes: "",
  });
  const [profile, setProfile] = useState<Record<string, { value: string; status: string }>>({});
  const [showProfile, setShowProfile] = useState(false);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });

  const create = useMutation({
    mutationFn: () =>
      post("/cases", {
        customer_name: f.customer_name,
        aliases: f.aliases.split(",").map((s: string) => s.trim()).filter(Boolean),
        industry: f.industry,
        jurisdiction: f.jurisdiction,
        service: f.service,
        engagement_type: f.engagement_type,
        target_date: f.target_date || null,
        lead_user_id: Number(f.lead_user_id),
        customer_contacts: f.contact_name ? [{ name: f.contact_name, role: f.contact_role }] : [],
        notes: f.notes,
        profile,
      }),
    onSuccess: (c: any) => nav(`/deals/${c.id}/sources`),
  });

  if (!isAdmin) return <p className="text-sm text-slate-500">Only admins can create deals.</p>;
  const valid = f.customer_name && f.industry && f.jurisdiction && f.service && f.lead_user_id;

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">New deal</h1>
        <p className="text-sm text-slate-500">
          About two minutes. This anchors the analysis: who the customer is (so other customers' material is recognised) and what we're
          offering them. Values you enter are treated as the team's belief, not as evidence.
        </p>
      </div>
      <form
        className="space-y-5"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) create.mutate();
        }}
      >
        <Card title="Required" help="The minimum needed to start. Everything else can be filled in later or discovered from documents.">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Customer name *" help="The prospective customer whose review we're going through.">
              <input className="input" value={f.customer_name} onChange={set("customer_name")} placeholder="e.g. Northstar Telecom" required />
            </Field>
            <Field label="Aliases" help="Other names used in documents, comma-separated. Used to recognise this customer vs other customers.">
              <input className="input" value={f.aliases} onChange={set("aliases")} placeholder="e.g. Northstar, NST" />
            </Field>
            <Field label="Industry *" help="Drives which reviews to expect and ranks reuse of answers from same-industry deals.">
              <input className="input" value={f.industry} onChange={set("industry")} placeholder="e.g. Telecommunications" required />
            </Field>
            <Field label="Jurisdiction *" help="Where the customer operates. Matters for residency and cross-border questions.">
              <input className="input" value={f.jurisdiction} onChange={set("jurisdiction")} placeholder="e.g. Canada" required />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Service & intended use *" help="What we're providing to this customer. Answers must describe THIS configuration, not the generic platform.">
                <textarea className="input" rows={2} value={f.service} onChange={set("service")} placeholder="e.g. AI operations assistant for internal network-support teams" required />
              </Field>
            </div>
            <Field label="Engagement" help="Pilot, production or renewal.">
              <select className="input" value={f.engagement_type} onChange={set("engagement_type")}>
                <option value="pilot">Pilot</option>
                <option value="production">Production</option>
                <option value="renewal">Renewal</option>
              </select>
            </Field>
            <Field label="Target date" help="Launch or go-live date. Evidence expiring before this date is flagged as a blocker.">
              <input className="input" type="date" value={f.target_date} onChange={set("target_date")} />
            </Field>
            <Field label="Lead *" help="Who owns this deal. Leads upload sources, approve answers and move stages. Anyone in the directory can lead.">
              <select className="input" value={f.lead_user_id} onChange={set("lead_user_id")} required>
                <option value="">Choose a lead…</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} — {u.title}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Customer contact" help="Main procurement contact. Customer requests are addressed to them.">
              <div className="flex gap-2">
                <input className="input" value={f.contact_name} onChange={set("contact_name")} placeholder="Name" />
                <input className="input" value={f.contact_role} onChange={set("contact_role")} placeholder="Role" />
              </div>
            </Field>
          </div>
        </Card>

        <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
          <button type="button" onClick={() => setShowProfile(!showProfile)} className="focus-ring flex w-full items-center gap-2 px-4 py-3 text-left text-sm font-semibold text-slate-800">
            {showProfile ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
            Deployment profile <span className="font-normal text-slate-500">(optional)</span>
          </button>
          {showProfile && (
            <div className="space-y-3 border-t border-slate-100 p-4">
              <p className="text-xs text-slate-500">
                For each item, say whether it's known, unknown, or waiting on a customer decision. Don't guess — “Unknown” is the right answer
                when you're not sure. Documents will suggest updates later.
              </p>
              {meta?.profile_fields.map((pf: any) => {
                const cur = profile[pf.key] || { value: "", status: "unknown" };
                const upd = (patch: any) => setProfile({ ...profile, [pf.key]: { ...cur, ...patch } });
                return (
                  <div key={pf.key} className="grid gap-2 sm:grid-cols-[180px_1fr_auto] sm:items-center">
                    <span className="label mb-0">
                      {pf.label}
                      <Tip content={pf.help}>
                        <span className="cursor-help text-slate-400">ⓘ</span>
                      </Tip>
                    </span>
                    <input className="input" value={cur.value} disabled={cur.status === "unknown"} placeholder={cur.status === "unknown" ? "Unknown" : pf.help}
                      onChange={(e) => upd({ value: e.target.value })} />
                    <div className="flex overflow-hidden rounded-md ring-1 ring-slate-300">
                      {STATUS_OPTS.map((o) => (
                        <Tip key={o.v} content={o.tip}>
                          <button type="button" onClick={() => upd({ status: o.v })}
                            className={cx("focus-ring px-2.5 py-1.5 text-xs", cur.status === o.v ? "bg-indigo-600 text-white" : "bg-white text-slate-600 hover:bg-slate-50")}>
                            {o.label}
                          </button>
                        </Tip>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <ErrorNote error={create.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={() => nav("/")}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={!valid} loading={create.isPending} tip={!valid ? "Fill in the required fields" : "Create the deal, then upload its sources"}>
            Create deal
          </Button>
        </div>
      </form>
    </div>
  );
}
