import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleSlash, Pencil, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, patch, post } from "../../api";
import { Badge, Button, Card, cx, Drawer, Empty, ErrorNote, InfoTip, Spinner, StateBadge, Tip } from "../../components/ui";
import { basename, CERTAINTY_INFO, fmtDateTime, KIND_INFO, STATE_INFO, STATE_ORDER } from "../../lib";
import { useUser } from "../../user";

export default function Requirements({ caseId }: { caseId: string }) {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const [track, setTrack] = useState("");
  const [state, setState] = useState(params.get("state") || "");
  const [showCovered, setShowCovered] = useState(false);
  const openId = params.get("open");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const { data, isLoading, error } = useQuery({ queryKey: ["requirements", caseId], queryFn: () => api(`/cases/${caseId}/requirements`) });

  const tracks = useMemo(() => Array.from(new Set((data || []).map((r: any) => r.track).filter(Boolean))).sort() as string[], [data]);
  const rows = (data || []).filter((r: any) =>
    (showCovered || !r.covered_by?.length) &&
    (!track || r.track === track) &&
    (!state || r.state === state) &&
    (!q || `${r.external_id} ${r.text}`.toLowerCase().includes(q.toLowerCase())),
  );
  const coveredCount = (data || []).filter((r: any) => r.covered_by?.length).length;

  return (
    <div className="space-y-4">
      <BulkApprove caseId={caseId} rows={rows} selected={selected} setSelected={setSelected} />
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
          <input className="input pl-8" placeholder="Search requirements…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <select className="input w-auto" value={track} onChange={(e) => setTrack(e.target.value)} aria-label="Track">
          <option value="">All tracks</option>
          {tracks.map((t) => <option key={t}>{t}</option>)}
        </select>
        <select className="input w-auto" value={state} onChange={(e) => setState(e.target.value)} aria-label="State">
          <option value="">All states</option>
          {STATE_ORDER.map((s) => <option key={s} value={s}>{STATE_INFO[s].label}</option>)}
        </select>
        {coveredCount > 0 && (
          <label className="flex items-center gap-1.5 text-sm text-slate-600">
            <input type="checkbox" checked={showCovered} onChange={(e) => setShowCovered(e.target.checked)} className="h-4 w-4 rounded border-slate-300" />
            Show {coveredCount} duplicate asks
            <InfoTip content="Requests from customer emails whose topics are already covered by questionnaire rows. Hidden by default so nothing is counted twice." />
          </label>
        )}
      </div>
      <ErrorNote error={error} />
      {isLoading ? (
        <Spinner />
      ) : !rows.length ? (
        <Empty>No requirements match.</Empty>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="min-w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="w-8 px-3 py-2">
                  <Tip content="Select every approvable answer shown (respects your filters)">
                    <input type="checkbox" aria-label="Select all approvable" className="h-4 w-4 rounded border-slate-300"
                      checked={rows.some(approvable) && rows.filter(approvable).every((r: any) => selected.has(r.answer_id))}
                      onChange={(e) => {
                        const ids = rows.filter(approvable).map((r: any) => r.answer_id);
                        const next = new Set(selected);
                        ids.forEach((id: number) => (e.target.checked ? next.add(id) : next.delete(id)));
                        setSelected(next);
                      }} />
                  </Tip>
                </th>
                <th className="px-3 py-2">ID</th>
                <th className="px-3 py-2">Requirement</th>
                <th className="hidden px-3 py-2 md:table-cell">Track</th>
                <th className="px-3 py-2">State</th>
                <th className="hidden px-3 py-2 sm:table-cell">Owner</th>
                <th className="hidden px-3 py-2 lg:table-cell">Answer</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r: any) => (
                <tr key={r.id} onClick={() => setParams({ open: String(r.id) })} className={cx("cursor-pointer hover:bg-slate-50", selected.has(r.answer_id) && "bg-indigo-50/50")}>
                  <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                    {approvable(r) && (
                      <input type="checkbox" aria-label={`Select ${r.external_id}`} className="h-4 w-4 rounded border-slate-300"
                        checked={selected.has(r.answer_id)}
                        onChange={(e) => {
                          const next = new Set(selected);
                          e.target.checked ? next.add(r.answer_id) : next.delete(r.answer_id);
                          setSelected(next);
                        }} />
                    )}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 font-mono text-xs text-slate-500">
                    {r.from_correspondence ? <Tip content={`From correspondence${r.requester ? ` (${r.requester})` : ""}`}><span>Ask</span></Tip> : r.external_id}
                  </td>
                  <td className="px-3 py-2">
                    <span className={cx("line-clamp-2", r.is_template && "text-slate-400")}>{r.text}</span>
                    {r.kind === "decision" && <Badge tone="blue" className="mt-1" tip="A decision the customer still has to make.">customer decision</Badge>}
                  </td>
                  <td className="hidden whitespace-nowrap px-3 py-2 text-slate-600 md:table-cell">{r.track}</td>
                  <td className="px-3 py-2"><StateBadge state={r.state} /></td>
                  <td className="hidden whitespace-nowrap px-3 py-2 text-slate-600 sm:table-cell">{r.owner}</td>
                  <td className="hidden px-3 py-2 lg:table-cell">{r.answer_status && <AnswerStatus s={r.answer_status} />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <RequirementDrawer id={openId} onClose={() => { params.delete("open"); setParams(params); }} caseId={caseId} />
    </div>
  );
}

const APPROVABLE_STATES = ["SUPPORTED", "SUPPORTED_UNVERIFIED", "WAITING_ON_CUSTOMER"];
function approvable(r: any) {
  return r.answer_id && r.answer_status === "draft" && APPROVABLE_STATES.includes(r.state);
}

function BulkApprove({ caseId, rows, selected, setSelected }: { caseId: string; rows: any[]; selected: Set<number>; setSelected: (s: Set<number>) => void }) {
  const qc = useQueryClient();
  const [ack, setAck] = useState(false);
  const [result, setResult] = useState<any>(null);
  const candidates = rows.filter(approvable);
  const verified = candidates.filter((r) => r.state === "SUPPORTED");
  const chosen = candidates.filter((r) => selected.has(r.answer_id));
  const needsAck = chosen.filter((r) => r.state !== "SUPPORTED").length;
  // Without the confirmation, approve only the verified ones and say so — never silently do nothing.
  const toApprove = needsAck > 0 && !ack ? chosen.filter((r) => r.state === "SUPPORTED") : chosen;
  const m = useMutation({
    mutationFn: () => post(`/cases/${caseId}/answers/approve`, { answer_ids: toApprove.map((r) => r.answer_id), acknowledge_unverified: ack }),
    onSuccess: (res) => {
      setResult(res);
      setSelected(new Set());
      setAck(false);
      ["requirements", "queue", "outbox", "overview", "req"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    },
  });
  if (!candidates.length && !result) return null;
  return (
    <div className="rounded-lg border border-indigo-200 bg-indigo-50/60 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1.5 text-sm font-medium text-slate-800">
          {candidates.length} answer(s) ready for approval
          <InfoTip content="Draft answers whose requirement can be answered now. Verified ones are backed by evidence or the owner's confirmation; unverified ones rely on drafts or hedged sources and need you to confirm you've checked them." />
        </span>
        <div className="ml-auto flex flex-wrap gap-2">
          <Button size="sm" disabled={!verified.length} onClick={() => setSelected(new Set(verified.map((r) => r.answer_id)))}
            tip="Select only answers backed by evidence or an owner's confirmation">
            Select verified ({verified.length})
          </Button>
          <Button size="sm" onClick={() => setSelected(new Set(candidates.map((r) => r.answer_id)))} tip="Select every approvable answer shown">
            Select all ({candidates.length})
          </Button>
          {selected.size > 0 && <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>Clear</Button>}
        </div>
      </div>
      {chosen.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-indigo-100 pt-3">
          {needsAck > 0 && (
            <label className={cx("flex items-start gap-2 rounded-md px-2.5 py-1.5 text-xs", ack ? "text-slate-700" : "bg-amber-50 text-amber-900 ring-1 ring-amber-200")}>
              <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-slate-300" checked={ack} onChange={(e) => setAck(e.target.checked)} />
              <span>
                {needsAck} selected answer(s) are unverified or conditional. Tick to confirm you've checked them with the owners
                {!ack && <> — otherwise only the {chosen.length - needsAck} verified one(s) are approved</>}.
              </span>
            </label>
          )}
          <Button variant="primary" size="sm" icon={<Check className="h-3.5 w-3.5" />} className="ml-auto" loading={m.isPending}
            onClick={() => m.mutate()} disabled={!toApprove.length}
            tip={!toApprove.length ? "Only unverified answers selected: tick the confirmation to approve them" : "Approve these answers. They're added to the answer library and the customer package."}>
            Approve {toApprove.length}{toApprove.length < chosen.length ? ` of ${chosen.length}` : ""} selected
          </Button>
        </div>
      )}
      <ErrorNote error={m.error} />
      {result && (
        <p className="mt-2 text-xs text-emerald-700">
          ✓ Approved {result.approved.length} answer(s). The customer package in the Outbox is being updated.{" "}
          {result.skipped.length > 0 && <Tip content={result.skipped.map((s: any) => s.reason).join(" · ")}><span className="underline decoration-dotted">{result.skipped.length} skipped</span></Tip>}
        </p>
      )}
    </div>
  );
}

function AnswerStatus({ s }: { s: string }) {
  const m: any = {
    draft: ["slate", "Draft written from admissible sources; waiting for the lead's approval."],
    approved: ["green", "Approved by the lead."],
    submitted: ["indigo", "Sent to the customer."],
    stale: ["orange", "New information changed the sources after approval. Review the new draft."],
  };
  return <Badge tone={m[s]?.[0]} tip={m[s]?.[1]}>{s}</Badge>;
}

function RequirementDrawer({ id, onClose, caseId }: { id: string | null; onClose: () => void; caseId: string }) {
  const { data, isLoading, error } = useQuery({ queryKey: ["req", id], queryFn: () => api(`/requirements/${id}`), enabled: !!id });
  const r = data?.requirement;
  return (
    <Drawer open={!!id} onClose={onClose} wide
      title={r ? <span className="flex flex-wrap items-center gap-2"><span className="font-mono text-sm text-slate-500">{r.external_id.startsWith("ASK-") ? "Customer ask" : r.external_id}</span>{data.state && <StateBadge state={data.state} />}</span> : "Requirement"}>
      {isLoading || !data ? <Spinner /> : error ? <ErrorNote error={error} /> : <Detail d={data} caseId={caseId} />}
    </Drawer>
  );
}

function Detail({ d, caseId }: { d: any; caseId: string }) {
  const r = d.requirement;
  const detail = d.detail || {};
  return (
    <div className="space-y-5">
      <div>
        <p className="text-base text-slate-900">{r.text}</p>
        <p className="mt-1 text-xs text-slate-500">
          {r.track} · from <b>{basename(r.source.document)}</b>
          {r.requester && <> · asked by {r.requester}</>}
          {d.owner && <> · owner <b>{d.owner.name}</b></>}
          {d.unknown_kind && <> · <Tip content={KIND_INFO[d.unknown_kind]?.help}><span className="underline decoration-dotted">{KIND_INFO[d.unknown_kind]?.label}</span></Tip></>}
        </p>
        {detail.reason && <p className="mt-2 rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-700">{detail.reason}</p>}
        {r.draft_answer && (
          <p className="mt-2 text-xs text-slate-500">
            Existing draft in the questionnaire: <code className="rounded bg-amber-50 px-1 text-amber-800">{r.draft_answer}</code>{" "}
            <InfoTip content="The working questionnaire's draft answer has no traceable source, so it is never used as evidence. It's shown so you can see whether it contradicts what the sources support." />
          </p>
        )}
      </div>

      <AnswerBlock d={d} caseId={caseId} />

      {detail.topics?.length > 0 && (
        <section>
          <h3 className="label">How the state was decided <InfoTip content="Each requirement maps to topics. For each topic, the rules keep admissible claims (right customer, right scope), rank them by authority and freshness, and flag gaps, expiry and conflicts. The requirement takes its worst topic's state." /></h3>
          <div className="space-y-3">
            {detail.topics.map((t: any) => <TopicBlock key={t.key} t={t} caseId={caseId} reqId={r.id} />)}
          </div>
        </section>
      )}

      {d.reuse?.length > 0 && (
        <section>
          <h3 className="label">Reuse from past deals <InfoTip content="Approved answers from other deals on the same topics, with an applicability check that compares that deal's configuration to this one. Wording can be reused; values always come from this deal's sources." /></h3>
          <ul className="space-y-2">
            {d.reuse.map((s: any) => (
              <li key={s.id} className="rounded-md border border-slate-200 p-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs text-slate-500">{s.source} · {s.industry}</span>
                  <Badge tone={s.verdict === "as_is" ? "green" : s.verdict === "reword" ? "orange" : "red"}
                    tip={{ as_is: "Facts match this deal (or are platform-wide).", reword: "Wording reusable, but some values differ.", not_applicable: "Configuration differs on a scope-defining point." }[s.verdict as string]}>
                    {{ as_is: "Reusable as-is", reword: "Reuse wording, update values", not_applicable: "Not applicable" }[s.verdict as string]}
                  </Badge>
                </div>
                <p className="mt-1">{s.answer_text}</p>
                <ul className="mt-1 text-xs text-slate-500">{s.reasons.map((x: string, i: number) => <li key={i}>• {x}</li>)}</ul>
              </li>
            ))}
          </ul>
        </section>
      )}

      {r.source.segment && (
        <section>
          <h3 className="label">Customer's original text</h3>
          <blockquote className="rounded-md border-l-4 border-slate-300 bg-slate-50 px-3 py-2 text-sm text-slate-600">{r.source.segment}</blockquote>
        </section>
      )}

      {d.history?.length > 0 && (
        <section>
          <h3 className="label">History <InfoTip content="How this requirement's state changed across analysis runs, and what triggered each change." /></h3>
          <ol className="space-y-1 text-xs text-slate-600">
            {d.history.map((h: any) => (
              <li key={h.run_id} className="flex flex-wrap items-center gap-2">
                <span className="text-slate-400">{fmtDateTime(h.at)}</span> <StateBadge state={h.state} /> <span>{h.trigger}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}

export function OwnerPicker({ caseId, topic, owner, source, onDone }: { caseId: string; topic: string; owner?: string; source?: string; onDone?: () => void }) {
  const qc = useQueryClient();
  const { users } = useUser();
  const m = useMutation({
    mutationFn: (user_id: number | null) => post(`/cases/${caseId}/owners`, { topic_key: topic, user_id }),
    onSuccess: () => {
      ["overview", "requirements", "req", "outbox"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      onDone?.();
    },
  });
  const srcInfo: any = {
    deal: ["indigo", "Assigned for this deal", "Set by the lead for this deal. Overrides the directory."],
    expertise: ["slate", "From directory", "This person's expertise area covers the topic (Company library → People)."],
    unassigned: ["red", "Unassigned", "Nobody in the directory covers this topic's area. Pick someone; until then it goes to the lead."],
  };
  const [tone, label, tip] = srcInfo[source || "expertise"] || srcInfo.expertise;
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <span className="text-slate-500">Owner:</span>
      <b className={source === "unassigned" ? "text-rose-700" : ""}>{owner || "Nobody"}</b>
      <Badge tone={tone} tip={tip}>{label}</Badge>
      <Tip content="Assign who should answer this topic on this deal. Logged in Activity; the question moves to their batched ask.">
        <select className="rounded-md border border-slate-300 bg-white px-1.5 py-0.5 text-xs" value="" disabled={m.isPending}
          onChange={(e) => e.target.value && m.mutate(e.target.value === "reset" ? null : Number(e.target.value))}>
          <option value="">Reassign…</option>
          {users.map((u) => <option key={u.id} value={u.id}>{u.name} — {u.title}</option>)}
          {source === "deal" && <option value="reset">↺ Back to directory default</option>}
        </select>
      </Tip>
      {m.error && <span className="text-rose-600">{String((m.error as any).message)}</span>}
    </div>
  );
}

function TopicBlock({ t, caseId }: { t: any; caseId: string; reqId: number }) {
  return (
    <div className="rounded-md border border-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-3 py-2">
        <span className="text-sm font-medium">{t.label}</span>
        <StateBadge state={t.state} />
      </div>
      <div className="space-y-2 p-3 text-sm">
        <OwnerPicker caseId={caseId} topic={t.key} owner={t.owner} source={t.owner_source} />
        {t.value_text && <p><span className="text-slate-500">Best supported value:</span> {t.value_text} {t.verified && <Badge tone="green">verified</Badge>}</p>}
        {t.blocker && <p className="text-rose-700"><b>Blocker:</b> {t.blocker}</p>}
        {t.deciding_question && <p className="text-amber-800"><b>Question that settles it:</b> {t.deciding_question}</p>}
        {t.notes?.map((n: string, i: number) => <p key={i} className="text-xs text-slate-600">• {n}</p>)}
        {t.used?.length > 0 && (
          <div>
            <p className="text-xs font-medium text-emerald-700">Used ({t.used.length})</p>
            <ul className="mt-1 space-y-1">{t.used.map((c: any) => <ClaimRow key={c.id} c={c} />)}</ul>
          </div>
        )}
        {t.gaps?.length > 0 && (
          <div>
            <p className="text-xs font-medium text-rose-700">Gaps stated by sources</p>
            <ul className="mt-1 space-y-1">{t.gaps.map((c: any) => <ClaimRow key={c.id} c={c} />)}</ul>
          </div>
        )}
        {t.rejected?.length > 0 && (
          <div>
            <p className="flex items-center gap-1 text-xs font-medium text-slate-500"><CircleSlash className="h-3 w-3" /> Not used ({t.rejected.length})</p>
            <ul className="mt-1 space-y-1">{t.rejected.map((c: any) => <ClaimRow key={c.id} c={c} reason={c.reason} />)}</ul>
          </div>
        )}
        {t.draft_mismatch?.length > 0 && <p className="text-xs text-amber-700">⚠ Questionnaire draft "{t.draft_mismatch[0].draft}" contradicts the supported value "{t.draft_mismatch[0].supported}".</p>}
      </div>
    </div>
  );
}

function ClaimRow({ c, reason }: { c: any; reason?: string }) {
  const ci = CERTAINTY_INFO[c.certainty];
  return (
    <li className={cx("rounded border px-2 py-1.5 text-xs", reason ? "border-slate-100 bg-slate-50 text-slate-500" : "border-emerald-100 bg-emerald-50/40")}>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="font-mono text-[10px] text-slate-400">c{c.id}</span>
        {ci && <Badge tone={ci.tone} tip={ci.help}>{ci.label}</Badge>}
        {c.company_level && <Badge tone="indigo" tip="Company library fact, shared by all deals">company</Badge>}
        <span className="text-slate-700">{c.value_text}</span>
      </div>
      <Tip content={<>“{c.quote}”</>}>
        <p className="mt-0.5 truncate text-slate-400">{basename(c.document)}{c.speaker ? ` · ${c.speaker}` : ""}</p>
      </Tip>
      {reason && <p className="mt-0.5 text-slate-600">↳ {reason}</p>}
    </li>
  );
}

function AnswerBlock({ d, caseId }: { d: any; caseId: string }) {
  const qc = useQueryClient();
  const a = d.answers?.[0];
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [ack, setAck] = useState(false);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["req", String(d.requirement.id)] });
    qc.invalidateQueries({ queryKey: ["requirements", caseId] });
    qc.invalidateQueries({ queryKey: ["queue"] });
    qc.invalidateQueries({ queryKey: ["outbox", caseId] });
  };
  const approve = useMutation({ mutationFn: () => post(`/answers/${a.id}/approve`, { acknowledge_unverified: ack }), onSuccess: refresh });
  const save = useMutation({ mutationFn: () => patch(`/answers/${a.id}`, { text }), onSuccess: () => { setEditing(false); refresh(); } });

  if (d.meta_answer && !a) {
    return (
      <Card title="Answer (computed from deal state)" help="This question is about the process itself, so it's answered directly from the system's blockers and approval rules — no AI writing involved.">
        <p className="text-sm">{d.meta_answer}</p>
      </Card>
    );
  }
  if (!a) {
    const why = d.state === "REQUIREMENT_UNDEFINED" ? "The question text is missing — nothing to answer yet."
      : ["UNKNOWN", "BLOCKED", "CONFLICTING"].includes(d.state) ? "No answer is drafted until the blockers/conflicts below are resolved. The system never guesses."
      : "No admissible sources to draft from yet.";
    return <div className="rounded-md border border-dashed border-slate-300 px-3 py-3 text-sm text-slate-500">{why}</div>;
  }
  const needsAck = d.state !== "SUPPORTED";
  return (
    <Card title={<>Draft answer <AnswerStatus s={a.status} /> <span className="text-xs font-normal text-slate-400">v{a.version}</span></>}
      help={d.meta_answer
        ? "This question is about the process itself, so the answer is computed from the deal's blockers and approval policy (no AI writing). It updates as the deal changes."
        : "Written only from the admissible claims shown below; every fact carries a [c#] citation. Checked by code: cited ids must be admissible and every number must appear in a cited claim."}>
      {d.meta_answer && <p className="mb-2 text-xs text-indigo-700">Computed from the deal's current state, not written by AI.</p>}
      {editing ? (
        <textarea className="input min-h-[120px]" value={text} onChange={(e) => setText(e.target.value)} />
      ) : (
        <p className="whitespace-pre-wrap text-sm leading-relaxed">{a.text}</p>
      )}
      {a.assumptions?.length > 0 && <div className="mt-3 text-xs"><b className="text-slate-600">Assumptions:</b><ul className="text-slate-600">{a.assumptions.map((x: string, i: number) => <li key={i}>• {x}</li>)}</ul></div>}
      {a.verify?.length > 0 && <div className="mt-2 text-xs"><b className="text-amber-700">Verify before sending:</b><ul className="text-amber-800">{a.verify.map((x: string, i: number) => <li key={i}>• {x}</li>)}</ul></div>}
      <ErrorNote error={approve.error || save.error} />
      {a.status === "draft" && (
        <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
          {needsAck && !editing && (
            <label className="flex items-start gap-2 text-xs text-slate-600">
              <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-slate-300" checked={ack} onChange={(e) => setAck(e.target.checked)} />
              {d.state === "WAITING_ON_CUSTOMER"
                ? "I understand this answer is conditional on a pending customer decision."
                : "I've verified the unverified points above with the owner (this answer relies on draft, hedged or generic sources)."}
            </label>
          )}
          <div className="flex flex-wrap gap-2">
            {editing ? (
              <>
                <Button size="sm" variant="primary" onClick={() => save.mutate()} loading={save.isPending}>Save</Button>
                <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
              </>
            ) : (
              <>
                <Button size="sm" variant="primary" icon={<Check className="h-3.5 w-3.5" />} onClick={() => approve.mutate()} loading={approve.isPending}
                  disabled={needsAck && !ack} tip={needsAck && !ack ? "Tick the confirmation first" : "Approve for sending. It is added to the answer library for reuse."}>
                  Approve
                </Button>
                <Button size="sm" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => { setText(a.text); setEditing(true); }} tip="Edit the wording before approving.">Edit</Button>
              </>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}
