import { useMutation, useQueryClient } from "@tanstack/react-query";
import { OwnerPicker } from "./Requirements";
import { AlertTriangle, ArrowRight, BookOpen, CheckCircle2, UserX, CircleHelp, Flag, GitBranch, History, ListChecks, Upload } from "lucide-react";
import { Link } from "react-router-dom";
import { post } from "../../api";
import { Badge, Card, Empty, InfoTip, ProgressBar, StateBadge, Tip } from "../../components/ui";
import { BAR, basename, KIND_INFO, OUTBOX_INFO, STAGE_INFO, STATE_INFO, STATE_ORDER } from "../../lib";

export default function Overview({ data, caseId }: { data: any; caseId: string }) {
  const ov = data.overview;
  if (!ov) {
    return (
      <div className="rounded-lg border border-dashed border-slate-300 bg-white p-10 text-center">
        <Upload className="mx-auto h-8 w-8 text-slate-400" />
        <p className="mt-2 text-sm text-slate-600">No analysis yet. Upload this deal's files to get started.</p>
        <Link to={`/deals/${caseId}/sources`} className="mt-3 inline-block text-sm font-medium text-indigo-600 hover:underline">
          Go to Sources →
        </Link>
      </div>
    );
  }
  const counts = ov.counts || {};
  const quick = (counts.SUPPORTED || 0) + (counts.SUPPORTED_UNVERIFIED || 0);
  const research = (counts.UNKNOWN || 0) + (counts.CONFLICTING || 0) + (counts.BLOCKED || 0);
  const customer = (counts.WAITING_ON_CUSTOMER || 0) + (counts.REQUIREMENT_UNDEFINED || 0);

  return (
    <div className="space-y-5">
      {ov.deadline?.at_risk && (
        <div className="flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <b>Deal at risk.</b> {ov.deadline.reasons.join(" · ")}
          </div>
        </div>
      )}

      {ov.unassigned?.length > 0 && (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-3">
          <p className="flex items-center gap-1.5 text-sm font-medium text-rose-800">
            <UserX className="h-4 w-4" /> {ov.unassigned.length} topic(s) have no owner
            <InfoTip content="Nobody in the directory covers these areas. Until you assign someone, the questions sit in the lead's batched ask as 'find an owner'. Assigning here applies to this deal only; to fix it for every deal, add the area to someone in Company library → People." />
          </p>
          <ul className="mt-2 space-y-2">
            {ov.unassigned.map((u: any) => (
              <li key={u.topic} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span>
                  <b>{u.label}</b>
                  {u.requirements.length > 0 && <span className="text-xs text-slate-600"> · holds up {u.requirements.join(", ")}</span>}
                </span>
                <OwnerPicker caseId={caseId} topic={u.topic} owner="Nobody" source="unassigned" />
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Requirements" value={ov.total} tip={`Distinct customer requirements. ${ov.covered_asks || 0} asks from correspondence are already covered by questionnaire rows and not double-counted.`} />
        <Stat label="Answer now" value={quick} tone="text-emerald-700" tip={KIND_INFO.quick.help} />
        <Stat label="Needs research" value={research} tone="text-rose-700" tip={KIND_INFO.research.help} />
        <Stat label="Customer input" value={customer} tone="text-sky-700" tip={KIND_INFO.customer.help} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2 xl:grid-cols-3">
        {/* 1. Required */}
        <Card title={<><ListChecks className="h-4 w-4 text-indigo-600" /> 1 · What is required</>}
          help="Requirements come only from customer documents (questionnaires and correspondence), grouped into review tracks. Stage is computed: 'Ready to submit' when every requirement in the track can be answered.">
          <ul className="space-y-3">
            {ov.tracks.filter((t: any) => t.total > 0 || t.requested !== "inferred").map((t: any) => {
              const parts = STATE_ORDER.map((s) => ({ value: t.by_state?.[s] || 0, className: BAR[STATE_INFO[s].tone], label: STATE_INFO[s].label }));
              return (
                <li key={t.track}>
                  <div className="mb-1 flex items-center justify-between gap-2 text-sm">
                    <span className="flex items-center gap-1.5 font-medium">
                      {t.track}
                      {t.requested === "requested" && <Badge tone="indigo" tip="The customer explicitly requested this review.">requested</Badge>}
                      {t.requested === "possible" && <Badge tone="orange" tip="The customer said this review may be triggered.">may apply</Badge>}
                    </span>
                    <Tip content={STAGE_INFO[t.stage]?.help + (t.manual_stage ? " (set manually)" : " (computed)")}>
                      <span className="text-xs text-slate-500">{t.quick}/{t.total} · {STAGE_INFO[t.stage]?.label || t.stage}</span>
                    </Tip>
                  </div>
                  <ProgressBar parts={parts} total={t.total} />
                </li>
              );
            })}
          </ul>
          <Link to={`/deals/${caseId}/requirements`} className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline">
            All requirements <ArrowRight className="h-3 w-3" />
          </Link>
        </Card>

        {/* 2. Known */}
        <Card title={<><CheckCircle2 className="h-4 w-4 text-emerald-600" /> 2 · What we know</>}
          help="Facts that passed the admissibility rules (right customer, right scope, most authoritative and freshest source). 'Verified' means evidence or a confirmation by the accountable owner." bodyClass="p-0">
          {!ov.known.length ? (
            <Empty>Nothing established yet.</Empty>
          ) : (
            <ul className="max-h-[420px] divide-y divide-slate-100 overflow-y-auto">
              {ov.known.map((k: any) => (
                <li key={k.topic} className="px-4 py-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-slate-500">{k.label}</span>
                    <span className="flex gap-1">
                      {k.company_level && <Badge tone="indigo" tip="From the company library: shared by every deal.">company</Badge>}
                      {k.verified ? <Badge tone="green" tip="Backed by evidence or confirmed by the owner.">verified</Badge>
                        : <Badge tone="teal" tip="Relies on a draft, hedged or generic source. Confirm before sending.">unverified</Badge>}
                    </span>
                  </div>
                  <p className="mt-0.5 text-sm">{k.value_text}</p>
                  <Tip content={<>Sources: {k.sources.map(basename).join(", ")}{k.notes?.length ? <><br />{k.notes.join(" · ")}</> : null}</>}>
                    <p className="mt-0.5 truncate text-xs text-slate-400">{k.sources.map(basename).join(", ")}</p>
                  </Tip>
                  {k.draft_mismatch && <p className="mt-0.5 text-xs text-amber-700">⚠ The questionnaire's existing draft answer contradicts this.</p>}
                </li>
              ))}
            </ul>
          )}
        </Card>

        {/* 3. Unresolved */}
        <Card title={<><CircleHelp className="h-4 w-4 text-sky-600" /> 3 · What's unresolved</>}
          help="Requirements that can't be answered yet, worst first. Each shows why and who can resolve it." bodyClass="p-0">
          {!ov.unresolved.length ? (
            <Empty>Everything can be answered.</Empty>
          ) : (
            <ul className="max-h-[420px] divide-y divide-slate-100 overflow-y-auto">
              {groupTemplates(ov.unresolved).map((u: any) => (
                <li key={u.key} className="px-4 py-2.5">
                  <Link to={u.link ? `/deals/${caseId}/requirements?open=${u.requirement_id}` : `/deals/${caseId}/requirements?state=REQUIREMENT_UNDEFINED`}
                    className="focus-ring block rounded hover:bg-slate-50">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs text-slate-500">{u.external_id}</span>
                      <StateBadge state={u.state} />
                      {u.owner && <span className="ml-auto text-xs text-slate-500">→ {u.owner}</span>}
                    </div>
                    <p className="mt-0.5 line-clamp-2 text-sm">{u.text}</p>
                    <p className="mt-0.5 line-clamp-2 text-xs text-slate-500">{u.reason}</p>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {/* 4. Blocking */}
        <Card title={<><AlertTriangle className="h-4 w-4 text-rose-600" /> 4 · What's blocking</>}
          help="Root causes: expired or missing evidence, explicit gaps, and conflicting sources — ranked by how many requirements each one holds up." bodyClass="p-0">
          {!ov.blocking.filter((b: any) => b.kind !== "dependency").length ? (
            <Empty>No blockers.</Empty>
          ) : (
            <ul className="max-h-[420px] divide-y divide-slate-100 overflow-y-auto">
              {ov.blocking.filter((b: any) => b.kind !== "dependency").map((b: any) => (
                <li key={b.topic} className="px-4 py-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{b.label}</span>
                    <Badge tone={b.state === "CONFLICTING" ? "orange" : "red"} tip={blockerHelp(b.kind)}>{blockerLabel(b.kind)}</Badge>
                  </div>
                  <p className="mt-0.5 text-sm text-slate-600">{b.blocker}</p>
                  {b.deciding_question && <p className="mt-1 text-xs text-slate-500"><b>To settle it:</b> {b.deciding_question}</p>}
                  <p className="mt-1 text-xs text-slate-500">
                    Owner <b>{b.owner || "—"}</b> ·{" "}
                    <Tip content={b.impacted.join(", ") || "No direct requirements"}><span className="underline decoration-dotted">holds up {b.impact_count} requirement(s)</span></Tip>
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {/* 5. Next */}
        <Card title={<><Flag className="h-4 w-4 text-indigo-600" /> 5 · What to do next</>}
          help="Ranked actions. Asks are batched one message per person, ordered by how many requirements they unblock. Nothing is sent automatically." bodyClass="p-0">
          {!ov.next?.length ? (
            <Empty>No actions right now.</Empty>
          ) : (
            <ol className="max-h-[420px] divide-y divide-slate-100 overflow-y-auto">
              {ov.next.map((a: any, i: number) => (
                <li key={i} className="flex items-start gap-3 px-4 py-2.5">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-indigo-50 text-xs font-semibold text-indigo-700">{i + 1}</span>
                  <div className="min-w-0 flex-1">
                    <Link to={`/deals/${caseId}/outbox`} className="text-sm font-medium hover:text-indigo-700">{a.label}</Link>
                    <div className="mt-0.5 flex flex-wrap gap-1.5 text-xs text-slate-500">
                      {OUTBOX_INFO[a.kind] && <Badge tip={OUTBOX_INFO[a.kind].help}>{OUTBOX_INFO[a.kind].label}</Badge>}
                      {a.status === "overdue" && <Badge tone="red">overdue</Badge>}
                      {a.unblocks > 0 && <span>covers {a.unblocks} requirement(s)</span>}
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </Card>

        {/* Critical path */}
        <Card title={<><GitBranch className="h-4 w-4 text-violet-600" /> Critical path</>}
          help="Unresolved root topics that other answers depend on. Resolving the top item unblocks the most requirements, e.g. inference region → cross-border → DPA.">
          {!ov.critical_path.length ? (
            <Empty>No dependency chains.</Empty>
          ) : (
            <ul className="space-y-3">
              {ov.critical_path.map((r: any) => (
                <li key={r.topic} className="text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{r.label}</span>
                    <StateBadge state={r.state} />
                  </div>
                  {r.chain.length > 0 && <p className="mt-0.5 text-xs text-slate-500">→ also unblocks: {r.chain.join(", ")}</p>}
                  <p className="mt-0.5 text-xs text-slate-500">
                    Ask <b>{r.owner}</b> · <Tip content={r.unblocks_ids.join(", ")}><span className="underline decoration-dotted">unblocks {r.unblocks}</span></Tip>
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {ov.skills && <Playbooks skills={ov.skills} />}

      <div className="grid gap-5 lg:grid-cols-2">
        <TrackBoard tracks={ov.tracks} caseId={caseId} decisions={ov.customer_decisions} />
        <Card title={<><History className="h-4 w-4 text-slate-500" /> What changed in the last analysis</>}
          help="Compared with the previous run: which requirements changed state and why the run happened.">
          <Diff diff={data.diff} trigger={data.run?.trigger} />
          {ov.events?.length > 0 && (
            <div className="mt-4 border-t border-slate-100 pt-3">
              <h3 className="label">Key dates & cadences <InfoTip content="Deadlines and meeting cadences extracted from customer correspondence." /></h3>
              <ul className="space-y-1 text-sm">
                {ov.events.map((e: any, i: number) => (
                  <li key={i}>• {e.text} {e.date_text && <span className="text-slate-500">({e.date_text})</span>}</li>
                ))}
              </ul>
            </div>
          )}
          {data.obligations?.length > 0 && (
            <div className="mt-4 border-t border-slate-100 pt-3">
              <h3 className="label">Post-approval obligations <InfoTip content="The deal is final-approved; new requests are tracked here instead of reopening it." /></h3>
              <ul className="space-y-1 text-sm">{data.obligations.map((o: any) => <li key={o.id}>• {o.text}</li>)}</ul>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

function Playbooks({ skills }: { skills: any }) {
  const heads = skills.heads_up || [];
  const anticipated = skills.anticipated || [];
  return (
    <Card
      title={<><BookOpen className="h-4 w-4 text-indigo-600" /> Playbooks: what the customer will likely ask next</>}
      help="Skills are packaged procurement know-how (Company library → Skills). Code decides which apply to this deal. Heads-ups are deterministic checks on this deal's facts. Anticipated asks are general practice, never counted as requirements."
      actions={
        <span className="flex flex-wrap justify-end gap-1">
          {skills.applied.map((s: any) => <Badge key={s.name} tone="indigo" tip={`${s.description} Applies because: ${s.why}`}>{s.name}</Badge>)}
          {skills.skipped?.length > 0 && (
            <Badge tip={skills.skipped.map((s: any) => `${s.name}: ${s.reason}`).join(" · ")}>{skills.skipped.length} not applicable</Badge>
          )}
        </span>
      }
    >
      <div className="grid gap-5 lg:grid-cols-2">
        <div>
          <h3 className="label">Heads-ups <InfoTip content="Raised by a playbook check on this deal's facts. If not already requested, the owner gets it in their batched ask so it's prepared before the customer follows up." /></h3>
          {!heads.length ? <Empty>No heads-ups.</Empty> : (
            <ul className="space-y-2.5">
              {heads.map((h: any, i: number) => (
                <li key={i} className="rounded-md border border-amber-200 bg-amber-50/60 px-3 py-2 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium text-amber-900">{h.title}</span>
                    {h.already_requested ? <Badge tone="blue" tip="The customer has already asked for this; it's tracked as a requirement.">already requested</Badge>
                      : <Badge tone="orange" tip="Added to the owner's batched ask in the Outbox.">→ {h.owner}</Badge>}
                  </div>
                  <p className="mt-1 text-slate-700">{h.message}</p>
                  {h.evidence && <p className="mt-1 text-xs text-slate-500">Because: {h.evidence} · <span className="font-mono">{h.skill}</span></p>}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <h3 className="label">Anticipated asks <InfoTip content="Typical questions for this review type or industry. Shown so the lead can prepare. Per Jai's rule, only the customer creates real requirements." /></h3>
          {!anticipated.length ? <Empty>None.</Empty> : (
            <ul className="max-h-72 space-y-1.5 overflow-y-auto text-sm">
              {anticipated.map((a: any, i: number) => (
                <li key={i} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-400" />
                  <span>
                    {a.text} <span className="text-xs text-slate-400">· {a.track} · {a.skill}</span>
                    {a.partly_covered_by?.length > 0 && (
                      <Tip content="These requirements already touch the same topics. Check whether they fully cover this ask.">
                        <span className="ml-1 text-xs text-slate-500 underline decoration-dotted">related: {a.partly_covered_by.join(", ")}</span>
                      </Tip>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Card>
  );
}

function groupTemplates(items: any[]) {
  const t = items.filter((u) => u.is_template);
  const rest = items.filter((u) => !u.is_template).map((u) => ({ ...u, key: u.requirement_id, link: true }));
  if (!t.length) return rest;
  const first = t[0];
  return [
    ...rest.filter((u) => u.state === "BLOCKED" || u.state === "CONFLICTING"),
    {
      key: "templates", external_id: `${first.external_id}…${t[t.length - 1].external_id}`, state: "REQUIREMENT_UNDEFINED", owner: first.owner,
      text: `${t.length} placeholder controls with no question text`, reason: "One request to the customer covers all of them.", link: false,
    },
    ...rest.filter((u) => u.state !== "BLOCKED" && u.state !== "CONFLICTING"),
  ];
}

function blockerLabel(k: string) {
  return ({ gap: "gap", expiry: "expired", conflict: "conflict", dependency: "dependency" } as any)[k] || k || "blocked";
}
function blockerHelp(k: string) {
  return ({
    gap: "A source explicitly says something is missing, pending or not approved.",
    expiry: "Evidence has expired or expires before the target date.",
    conflict: "Sources of equal authority disagree.",
    dependency: "Waiting on another unresolved topic.",
  } as any)[k];
}

function Stat({ label, value, tip, tone }: { label: string; value: number; tip: string; tone?: string }) {
  return (
    <Tip content={tip}>
      <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 shadow-sm">
        <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
        <div className={`mt-1 text-2xl font-semibold ${tone || "text-slate-900"}`}>{value}</div>
      </div>
    </Tip>
  );
}

function CustomerDecisions({ items }: { items: any[] }) {
  if (!items?.length) return null;
  const label: any = { approved: "Approved", approved_with_conditions: "Approved with conditions", rejected: "Rejected" };
  return (
    <div className="mt-4 border-t border-slate-100 pt-3">
      <h3 className="label">From the customer <InfoTip content="Review decisions found in customer messages. They are applied automatically only to tracks you've marked Submitted, when the decision came after the submission and nothing in the track is open. Otherwise they're held, with the reason." /></h3>
      <ul className="space-y-1.5 text-xs">
        {items.map((d, i) => (
          <li key={i} className="flex flex-wrap items-start gap-1.5">
            <Badge tone={d.decision === "rejected" ? "red" : "green"}>{d.track === "ALL" ? "All reviews" : d.track}: {label[d.decision]}</Badge>
            <Badge tone={d.status === "applied" ? "indigo" : "orange"} tip={d.note || undefined}>{d.status === "applied" ? "applied" : "held"}</Badge>
            <span className="italic text-slate-500">“{d.quote}”</span>
            {d.status !== "applied" && d.note && <span className="w-full text-amber-700">↳ {d.note}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function TrackBoard({ tracks, caseId, decisions }: { tracks: any[]; caseId: string; decisions?: any[] }) {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: ({ id, stage }: any) => post(`/cases/${caseId}/tracks/${id}/stage`, { stage: stage || null }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["overview", caseId] }),
  });
  const visible = tracks.filter((t) => t.total > 0 || t.requested !== "inferred");
  return (
    <Card title="Review tracks" help="Each review runs in parallel with its own stage. Computed stages update automatically; set a manual stage for events the system can't see (submitted, approved…). A manual stage resets if the customer sends new requirements for that track.">
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
            <tr><th className="py-1 pr-3">Track</th><th className="py-1 pr-3">Ready</th><th className="py-1">Stage</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {visible.map((t) => (
              <tr key={t.track}>
                <td className="py-2 pr-3 font-medium">
                  {t.track}
                  {t.decided_by_customer && <Tip content={`Set from the customer's message: “${t.decided_by_customer}”`}><span className="ml-1 text-xs text-indigo-600">✓ customer</span></Tip>}
                </td>
                <td className="py-2 pr-3 text-slate-600">{t.quick}/{t.total}</td>
                <td className="py-2">
                  <select
                    className="rounded-md border border-slate-300 bg-white px-2 py-1 text-xs"
                    value={t.manual_stage || ""}
                    onChange={(e) => m.mutate({ id: t.id, stage: e.target.value })}
                    title="Set a manual stage, or leave as computed"
                  >
                    <option value="">{STAGE_INFO[t.computed_stage]?.label} (computed)</option>
                    {["approved_internally", "submitted", "customer_follow_up", "approved", "approved_with_conditions", "rejected"].map((s) => (
                      <option key={s} value={s}>{STAGE_INFO[s].label}</option>
                    ))}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <CustomerDecisions items={decisions || []} />
    </Card>
  );
}

function Diff({ diff, trigger }: { diff: any; trigger?: string }) {
  if (!diff) return <Empty>No runs yet.</Empty>;
  if (!diff.previous_run) return <p className="text-sm text-slate-600">First analysis: {diff.new} requirement(s) found. <span className="text-slate-400">({trigger})</span></p>;
  const changes = diff.changes || [];
  return (
    <div>
      <p className="mb-2 text-xs text-slate-500">Triggered by: {trigger}</p>
      {!changes.length ? (
        <p className="text-sm text-slate-600">No requirement changed state.</p>
      ) : (
        <ul className="max-h-60 space-y-1.5 overflow-y-auto text-sm">
          {changes.map((c: any) => (
            <li key={c.requirement_id} className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-xs text-slate-500">{c.external_id.startsWith("ASK-") ? "Ask" : c.external_id}</span>
              {c.from ? <StateBadge state={c.from} /> : <Badge tone="indigo">new</Badge>}
              <ArrowRight className="h-3 w-3 text-slate-400" />
              <StateBadge state={c.to} />
              <span className="min-w-0 flex-1 truncate text-xs text-slate-500">{c.text}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
