import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api, patch, post } from "../api";
import Markdown from "../components/Markdown";
import { Badge, Button, Card, cx, Empty, ErrorNote, InfoTip, Spinner, Tabs } from "../components/ui";
import { CERTAINTY_INFO, DOC_TYPE_INFO, fmtDate, fmtDateTime } from "../lib";
import { useUser } from "../user";

export default function LibraryPage() {
  const [tab, setTab] = useState("evidence");
  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <div>
        <h1 className="flex items-center gap-2 text-xl font-semibold text-slate-900">
          Company library
          <InfoTip content="Facts that belong to Lantern as a company, not to one deal. Uploaded once, used by every deal. Renewing a certificate here updates all deals at once." />
        </h1>
        <p className="text-sm text-slate-500">Shared evidence, documents, people and previously approved answers.</p>
      </div>
      <div className="border-b border-slate-200">
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { key: "evidence", label: "Evidence & facts", tip: "Company-level facts extracted from library documents, with validity." },
            { key: "documents", label: "Documents", tip: "Files in the company library. Admins can upload." },
            { key: "people", label: "People", tip: "Employee directory: expertise areas decide who gets asked about what." },
            { key: "answers", label: "Answer library", tip: "Approved answers from past deals, reused with an applicability check." },
            { key: "skills", label: "Skills", tip: "Procurement playbooks: packaged know-how for a review type or industry. Add a folder to add a skill." },
          ]}
        />
      </div>
      {tab === "evidence" && <Evidence />}
      {tab === "documents" && <Documents />}
      {tab === "people" && <People />}
      {tab === "answers" && <Answers />}
      {tab === "skills" && <Skills />}
    </div>
  );
}

function Skills() {
  const { data, isLoading } = useQuery({ queryKey: ["lib-skills"], queryFn: () => api("/library/skills") });
  if (isLoading) return <Spinner />;
  if (!data?.length) return <Empty>No skills installed. Add a folder under backend/skills/.</Empty>;
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">
        Each skill is a folder with a <code>SKILL.md</code>. The system decides <b>deterministically</b> which deals a skill applies to
        (by industry, jurisdiction or the topics the customer asks about). It then adds drafting guidance, raises heads-ups before the
        customer asks, and lists anticipated questions. The Ask-the-deal assistant can load the full text.
      </p>
      {data.map((s: any) => (
        <Card key={s.name} title={<span className="font-mono text-sm">{s.name}</span>}
          actions={<span className="text-xs text-slate-400">{s.path}</span>}>
          <p className="text-sm text-slate-700">{s.description}</p>
          <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
            {Object.entries(s.applies_when || {}).map(([k, v]: any) => (
              <Badge key={k} tip="Applicability condition (all must match)">{k.replace("_any", "")}: {v.join(", ")}</Badge>
            ))}
            <Badge tone="indigo" tip="Deterministic checks that raise heads-ups">{s.checks} check(s)</Badge>
            <Badge tone="indigo" tip="Likely customer asks, shown as anticipated (never as requirements)">{s.anticipated} anticipated ask(s)</Badge>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Applies to: {s.used_by.length ? s.used_by.map((u: any) => <span key={u.id} title={u.why} className="mr-2 underline decoration-dotted">{u.customer_name}</span>) : "no deals right now"}
          </p>
          <details className="mt-3">
            <summary className="cursor-pointer text-sm text-indigo-600">Read the playbook</summary>
            <div className="mt-2 rounded-md bg-slate-50 p-3 text-sm"><Markdown text={s.body} /></div>
          </details>
        </Card>
      ))}
    </div>
  );
}

function Evidence() {
  const { data, isLoading } = useQuery({ queryKey: ["lib-evidence"], queryFn: () => api("/library/evidence") });
  if (isLoading) return <Spinner />;
  if (!data?.length) return <Empty>No company-level facts yet. Upload evidence in the Documents tab.</Empty>;
  const tone: any = { valid: "green", expiring: "orange", expired: "red", gap: "red" };
  const help: any = {
    valid: "Valid and usable as evidence.",
    expiring: "Expires within 45 days.",
    expired: "Expired: blocks every deal that relies on it.",
    gap: "The document states something missing or pending.",
  };
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="min-w-full text-sm">
        <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="px-4 py-2">Topic</th>
            <th className="px-4 py-2">Fact</th>
            <th className="px-4 py-2">Status</th>
            <th className="px-4 py-2">Valid until</th>
            <th className="px-4 py-2">Source</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {data.map((e: any) => (
            <tr key={e.id}>
              <td className="px-4 py-2 font-medium">{e.label}</td>
              <td className="px-4 py-2 text-slate-600">
                {e.value_text}{" "}
                <Badge tone={CERTAINTY_INFO[e.certainty]?.tone} tip={CERTAINTY_INFO[e.certainty]?.help}>{CERTAINTY_INFO[e.certainty]?.label}</Badge>
              </td>
              <td className="px-4 py-2"><Badge tone={tone[e.status]} tip={help[e.status]}>{e.status}</Badge></td>
              <td className="px-4 py-2">{fmtDate(e.valid_until)}</td>
              <td className="px-4 py-2 text-xs text-slate-500">{e.document}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Documents() {
  const { isAdmin } = useUser();
  const qc = useQueryClient();
  const ref = useRef<HTMLInputElement>(null);
  const { data, isLoading } = useQuery({
    queryKey: ["lib-docs"],
    queryFn: () => api("/library/documents"),
    refetchInterval: (q) => ((q.state.data as any)?.active_run ? 1500 : false),
  });
  const up = useMutation({
    mutationFn: (files: FileList) => {
      const fd = new FormData();
      Array.from(files).forEach((f) => fd.append("files", f));
      return post("/library/documents", fd);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["lib-docs"] });
      qc.invalidateQueries({ queryKey: ["lib-evidence"] });
    },
  });
  return (
    <div className="space-y-4">
      {isAdmin && (
        <Card title="Upload to company library" help="Company-wide evidence (certificates, audit reports, insurance). After analysis, every deal is re-evaluated automatically.">
          <input ref={ref} type="file" multiple hidden onChange={(e) => e.target.files?.length && up.mutate(e.target.files)} />
          <Button icon={<Upload className="h-4 w-4" />} onClick={() => ref.current?.click()} loading={up.isPending}>
            Choose files
          </Button>
          <ErrorNote error={up.error} />
          {data?.active_run && <p className="mt-2 text-xs text-indigo-600">Analysing… {data.active_run.progress?.split("\n").pop()}</p>}
        </Card>
      )}
      {isLoading ? (
        <Spinner />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="min-w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2">File</th>
                <th className="px-4 py-2">Type</th>
                <th className="px-4 py-2">Facts</th>
                <th className="px-4 py-2">Added</th>
                <th className="px-4 py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data?.documents?.map((d: any) => (
                <tr key={d.id}>
                  <td className="px-4 py-2 font-medium">
                    {d.filename}
                    {d.meta?.promoted_from && <div className="text-xs font-normal text-slate-500">Promoted from a deal source (company-wide facts only)</div>}
                  </td>
                  <td className="px-4 py-2">
                    {d.doc_type && <Badge tip={DOC_TYPE_INFO[d.doc_type]?.help}>{DOC_TYPE_INFO[d.doc_type]?.label}</Badge>}
                  </td>
                  <td className="px-4 py-2">{d.claims}</td>
                  <td className="px-4 py-2 text-xs text-slate-500">{fmtDateTime(d.uploaded_at)}</td>
                  <td className="px-4 py-2"><Badge tone={d.status === "extracted" ? "green" : d.status === "needs_review" ? "orange" : "slate"}>{d.status}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function People() {
  const { isAdmin } = useUser();
  const { data, isLoading } = useQuery({ queryKey: ["lib-people"], queryFn: () => api("/library/people") });
  if (isLoading || !data) return <Spinner />;
  const uncovered = data.areas.filter((a: any) => !a.covered);
  return (
    <div className="space-y-4">
      <Card title="Expertise areas" help="Every topic belongs to an area; whoever has the area is asked about its topics on every deal. An area nobody covers leaves its questions unassigned: they go to the deal lead to find an owner, never dropped.">
        <div className="flex flex-wrap gap-2">
          {data.areas.map((a: any) => (
            <Badge key={a.key} tone={a.covered ? "green" : "red"}
              tip={a.covered
                ? `Owner: ${a.owner}${a.shared_with.length ? ` (also: ${a.shared_with.join(", ")} — the most specialised person wins, ties alphabetical)` : ""}. Topics: ${a.topics.join(", ")}`
                : `Nobody covers this area. Topics: ${a.topics.join(", ") || "none"}`}>
              {a.label}: {a.covered ? a.owner : "nobody"}{a.shared_with.length > 0 && ` +${a.shared_with.length}`}
            </Badge>
          ))}
        </div>
        {uncovered.length > 0 && (
          <p className="mt-3 text-sm text-rose-700">
            {uncovered.map((a: any) => a.label).join(", ")}: no one in the directory covers {uncovered.length > 1 ? "these" : "this"}.
            {isAdmin ? " Add the area to someone below, or assign an owner per deal on the requirement." : " An admin can add it to someone."}
          </p>
        )}
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        {data.people.map((p: any) => <PersonCard key={p.id} p={p} areas={data.areas} canEdit={isAdmin} />)}
      </div>
    </div>
  );
}

function PersonCard({ p, areas, canEdit }: { p: any; areas: any[]; canEdit: boolean }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [sel, setSel] = useState<string[]>(p.expertise_areas || []);
  const save = useMutation({
    mutationFn: () => patch(`/users/${p.id}`, { expertise_areas: sel }),
    onSuccess: () => { setEditing(false); qc.invalidateQueries({ queryKey: ["lib-people"] }); qc.invalidateQueries({ queryKey: ["users"] }); },
  });
  const label = (k: string) => areas.find((a) => a.key === k)?.label || k;
  return (
    <Card title={<>{p.name} {p.role === "admin" && <Badge tone="indigo">Admin</Badge>}</>}
      actions={canEdit && !editing ? <Button size="sm" variant="ghost" onClick={() => { setSel(p.expertise_areas || []); setEditing(true); }}
        tip="Change which areas this person owns. Every deal is re-analysed so asks move to the right person.">Edit areas</Button> : null}>
      <p className="text-sm text-slate-600">{p.title} · {p.knowledge}</p>
      <p className="mt-1 text-xs text-slate-500">Typically: {p.typical_response}</p>
      {p.leads?.length > 0 && <p className="mt-2 text-xs">Leads: <b>{p.leads.join(", ")}</b></p>}
      {editing ? (
        <div className="mt-3 space-y-2">
          <div className="flex flex-wrap gap-2">
            {areas.map((a) => (
              <label key={a.key} className={cx("flex items-center gap-1.5 rounded-md px-2 py-1 text-xs ring-1",
                sel.includes(a.key) ? "bg-indigo-50 text-indigo-800 ring-indigo-200" : "ring-slate-200")}>
                <input type="checkbox" className="h-3.5 w-3.5" checked={sel.includes(a.key)}
                  onChange={(e) => setSel(e.target.checked ? [...sel, a.key] : sel.filter((x) => x !== a.key))} />
                {a.label}
              </label>
            ))}
          </div>
          <ErrorNote error={save.error} />
          <div className="flex gap-2">
            <Button size="sm" variant="primary" onClick={() => save.mutate()} loading={save.isPending}>Save & re-analyse deals</Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
          </div>
        </div>
      ) : (
        <>
          <p className="label mt-3">Areas <InfoTip content="Expertise areas set by an admin. If several people share an area, the most specialised one (fewest areas) owns it; ties go alphabetically. Others are backups." /></p>
          <div className="flex flex-wrap gap-1">
            {(p.expertise_areas || []).map((a: string) => {
              const backup = p.backup_areas?.includes(a);
              return (
                <Badge key={a} tone={backup ? "slate" : "indigo"}
                  tip={backup ? "Backup: someone more specialised owns this area, so its topics go to them." : "Owner of this area's topics."}>
                  {label(a)}{backup && " (backup)"}
                </Badge>
              );
            })}
            {!p.expertise_areas?.length && <span className="text-xs text-slate-400">No areas</span>}
          </div>
          <p className="label mt-3">Gets asked about <InfoTip content="Topics this person owns through their areas. Questions on these topics go to them on every deal, unless the deal assigns someone else." /></p>
          <div className="flex flex-wrap gap-1">
            {p.topics.slice(0, 8).map((t: string) => <Badge key={t}>{t}</Badge>)}
            {p.topics.length > 8 && <Badge tip={p.topics.slice(8).join(", ")}>+{p.topics.length - 8} more</Badge>}
            {!p.topics.length && <span className="text-xs text-slate-400">Nothing, as a backup only</span>}
          </div>
        </>
      )}
    </Card>
  );
}

function Answers() {
  const { data, isLoading } = useQuery({ queryKey: ["lib-answers"], queryFn: () => api("/library/answers") });
  if (isLoading) return <Spinner />;
  if (!data?.length) return <Empty>No approved answers yet.</Empty>;
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">
        When a new deal asks about the same topics, these are suggested with a verdict: reusable as-is, reuse wording but update values, or not
        applicable because the configuration differs.
      </p>
      {data.map((a: any) => (
        <Card key={a.id} title={<span className="font-normal text-slate-600"><b className="text-slate-800">{a.source}</b> · {a.industry}</span>}>
          <p className="text-xs text-slate-500">{a.requirement_text}</p>
          <p className="mt-1 text-sm">{a.answer_text}</p>
          <div className="mt-2 flex flex-wrap gap-1">
            {Object.entries(a.config || {}).map(([k, v]: any) => (
              <Badge key={k} tip="Configuration this answer was true for">{k}: {v}</Badge>
            ))}
          </div>
        </Card>
      ))}
    </div>
  );
}
