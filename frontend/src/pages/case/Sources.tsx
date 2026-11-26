import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardPaste, Download, FolderUp, Library, Upload } from "lucide-react";
import { useUser } from "../../user";
import { useRef, useState } from "react";
import { api, download, patch, post } from "../../api";
import { Badge, Button, Card, cx, Drawer, Empty, ErrorNote, Field, InfoTip, Spinner, Tip } from "../../components/ui";
import { basename, CERTAINTY_INFO, DOC_TYPE_INFO, fmtDateTime, SCOPE_INFO } from "../../lib";

export default function Sources({ caseId }: { caseId: string }) {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const dirRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [openDoc, setOpenDoc] = useState<number | null>(null);
  const [lastUpload, setLastUpload] = useState<any>(null);
  const { data, isLoading, error } = useQuery({
    queryKey: ["documents", caseId],
    queryFn: () => api(`/cases/${caseId}/documents`),
    refetchInterval: (q) => ((q.state.data as any)?.active_run ? 1500 : false),
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["documents", caseId] });
    qc.invalidateQueries({ queryKey: ["overview", caseId] });
  };
  const upload = useMutation({
    mutationFn: (files: File[]) => {
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f, (f as any).webkitRelativePath || f.name));
      return post(`/cases/${caseId}/documents`, fd);
    },
    onSuccess: (r) => { setLastUpload(r); refresh(); },
  });

  const onFiles = (list: FileList | null) => list?.length && upload.mutate(Array.from(list));

  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Upload files" help="Any customer email, questionnaire, internal note, config draft or evidence. Supported: txt, md, csv, xlsx, pdf, docx, eml, msg. Identical files already in the company library are linked rather than duplicated.">
          <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); onFiles(e.dataTransfer.files); }}
            className={cx("flex flex-col items-center justify-center gap-3 rounded-md border-2 border-dashed px-4 py-8 text-center", drag ? "border-indigo-400 bg-indigo-50" : "border-slate-300")}
          >
            <Upload className="h-6 w-6 text-slate-400" />
            <p className="text-sm text-slate-600">Drop files here, or</p>
            <div className="flex flex-wrap justify-center gap-2">
              <input ref={fileRef} type="file" multiple hidden onChange={(e) => onFiles(e.target.files)} />
              {/* @ts-expect-error non-standard attribute for folder upload */}
              <input ref={dirRef} type="file" webkitdirectory="" multiple hidden onChange={(e) => onFiles(e.target.files)} />
              <Button size="sm" icon={<Upload className="h-3.5 w-3.5" />} onClick={() => fileRef.current?.click()} loading={upload.isPending}>Choose files</Button>
              <Button size="sm" icon={<FolderUp className="h-3.5 w-3.5" />} onClick={() => dirRef.current?.click()} tip="Upload a whole working folder at once (keeps sub-folder names as hints).">Choose folder</Button>
            </div>
          </div>
          <ErrorNote error={upload.error} />
          {lastUpload && (
            <p className="mt-2 text-xs text-slate-500">
              {lastUpload.files.filter((f: any) => f.outcome === "new" || f.outcome === "new_version").length} new ·{" "}
              {lastUpload.files.filter((f: any) => f.outcome === "library_duplicate").length} already in company library ·{" "}
              {lastUpload.files.filter((f: any) => f.outcome === "duplicate").length} already uploaded
            </p>
          )}
        </Card>
        <PasteCard caseId={caseId} onDone={refresh} />
      </div>

      <Card title={`Sources (${data?.documents?.length || 0})`} help="How each source was classified. Type and scope decide how much it is trusted: e.g. another customer's answers are never evidence, and a generic product doc can't establish this customer's configuration. Click a row to check or correct it." bodyClass="p-0">
        <ErrorNote error={error} />
        {isLoading ? <Spinner /> : !data?.documents?.length ? <Empty>No sources yet.</Empty> : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-2">Source</th>
                  <th className="px-4 py-2">Type</th>
                  <th className="hidden px-4 py-2 md:table-cell">Scope</th>
                  <th className="hidden px-4 py-2 sm:table-cell">Extracted</th>
                  <th className="px-4 py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.documents.map((d: any) => (
                  <tr key={d.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setOpenDoc(d.id)}>
                    <td className="px-4 py-2">
                      <div className="font-medium">{basename(d.filename)}</div>
                      <div className="text-xs text-slate-400">{d.filename.includes("/") ? d.filename.split("/").slice(0, -1).join("/") + " · " : ""}{fmtDateTime(d.uploaded_at)}{d.author ? ` · ${d.author}` : ""}</div>
                    </td>
                    <td className="px-4 py-2">
                      {d.doc_type && <Badge tip={DOC_TYPE_INFO[d.doc_type]?.help}>{DOC_TYPE_INFO[d.doc_type]?.label}</Badge>}
                      {d.tags_source === "human" && <Badge tone="indigo" className="ml-1" tip="Tags set by a person — they override the AI's classification.">human</Badge>}
                      {d.promoted_to && <Badge tone="green" className="ml-1" tip="Its company-wide facts were promoted to the company library and apply to every deal.">promoted</Badge>}
                      {!d.promoted_to && d.platform_claims > 0 && d.status !== "duplicate" && (
                        <Badge tone="indigo" className="ml-1" tip="Has facts that are true company-wide. Open it to promote them to the company library.">{d.platform_claims} company-wide</Badge>
                      )}
                    </td>
                    <td className="hidden px-4 py-2 md:table-cell">
                      {d.scope && <Badge tone={d.scope === "other_customer" ? "orange" : d.scope === "this_customer" ? "green" : "slate"} tip={SCOPE_INFO[d.scope]?.help}>
                        {SCOPE_INFO[d.scope]?.label}{d.scope_customer ? `: ${d.scope_customer}` : ""}
                      </Badge>}
                    </td>
                    <td className="hidden px-4 py-2 text-xs text-slate-600 sm:table-cell">
                      {d.requirements > 0 && <div>{d.requirements} requirements</div>}
                      {d.claims > 0 && <div>{d.claims} claims</div>}
                    </td>
                    <td className="px-4 py-2"><DocStatus d={d} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <DocDrawer id={openDoc} onClose={() => setOpenDoc(null)} caseId={caseId} />
    </div>
  );
}

function PromoteCard({ d, caseId, facts }: { d: any; caseId: string; facts: any[] }) {
  const { isAdmin } = useUser();
  const qc = useQueryClient();
  const [res, setRes] = useState<any>(null);
  const m = useMutation({
    mutationFn: () => post(`/documents/${d.id}/promote`),
    onSuccess: (r) => {
      setRes(r);
      ["doc", "documents", "overview", "lib-docs", "lib-evidence", "cases"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    },
  });
  if (d.status === "duplicate" || (!facts.length && !d.promoted_to)) return null;
  return (
    <Card title={<><Library className="h-4 w-4 text-indigo-600" /> Company-wide facts</>}
      help="Some facts are true for the whole company (encryption, IAM, incident response, evaluation…), not just this customer. Promoting copies ONLY those into the company library so every deal can use them. Facts about this customer's configuration (providers, regions, retention) stay on this deal. The original is unchanged.">
      {d.promoted_to ? (
        <p className="text-sm text-emerald-700">✓ Promoted. Its company-wide facts are in the company library and apply to every deal.</p>
      ) : res ? (
        <p className="text-sm text-emerald-700">
          ✓ Promoted {res.promoted} company-wide fact(s) ({res.topics.join(", ")}). {res.kept_deal_specific} deal-specific fact(s) stayed on
          this deal. Every deal is being re-analysed.
        </p>
      ) : (
        <>
          <p className="text-sm text-slate-700">
            These <b>{facts.length}</b> fact(s) are true for the whole company, but other deals can't use them yet. Promoting copies exactly these:
          </p>
          <ul className="mt-2 space-y-1.5">
            {facts.map((f) => (
              <li key={f.id} className="rounded border border-slate-200 px-2.5 py-1.5 text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge tone={CERTAINTY_INFO[f.certainty]?.tone} tip={CERTAINTY_INFO[f.certainty]?.help}>{CERTAINTY_INFO[f.certainty]?.label}</Badge>
                  <span className="font-medium text-slate-700">{f.label}</span>
                  {f.speaker && <span className="text-slate-400">· {f.speaker}</span>}
                </div>
                <p className="mt-0.5 text-slate-700">{f.value_text}</p>
                <p className="mt-0.5 italic text-slate-400">“{f.quote}”</p>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-slate-500">
            Not included: anything about this customer's configuration or naming this customer, caveats, open questions and hedged remarks.
          </p>
          {isAdmin ? (
            <Button size="sm" className="mt-3" icon={<Library className="h-3.5 w-3.5" />} loading={m.isPending}
              onClick={() => confirm("Copy this source's company-wide facts into the company library? They will apply to every deal.") && m.mutate()}
              tip="Admins only, since it affects every deal. Logged in Activity.">
              Promote to company library
            </Button>
          ) : (
            <p className="mt-2 text-xs text-slate-500">Ask an admin to promote it. It affects every deal.</p>
          )}
          <ErrorNote error={m.error} />
        </>
      )}
    </Card>
  );
}

function DocStatus({ d }: { d: any }) {
  const m: any = {
    parsed: ["slate", "Stored and parsed; waiting for analysis."],
    classified: ["slate", "Classified; extracting."],
    extracted: ["green", "Analysed."],
    duplicate: ["indigo", d.meta?.note || "Identical to a file already stored."],
    needs_review: ["orange", d.error || "AI step failed — set the tags manually and it will be re-analysed."],
    error: ["red", d.error || "Could not parse this file."],
    superseded: ["slate", "Replaced by a newer version of the same file."],
  };
  const [tone, tip] = m[d.status] || ["slate", ""];
  return <Badge tone={tone} tip={tip}>{d.status === "duplicate" ? "in library" : d.status.replace("_", " ")}</Badge>;
}

function PasteCard({ caseId, onDone }: { caseId: string; onDone: () => void }) {
  const [text, setText] = useState("");
  const [author, setAuthor] = useState("");
  const [asOf, setAsOf] = useState("");
  const m = useMutation({
    mutationFn: () => post(`/cases/${caseId}/paste`, { text, author, as_of: asOf }),
    onSuccess: () => { setText(""); setAuthor(""); setAsOf(""); onDone(); },
  });
  return (
    <Card title={<><ClipboardPaste className="h-4 w-4 text-indigo-600" /> Paste an update</>}
      help="Fastest way to add a reply: a Slack message, an email snippet, a customer answer. It's analysed like any file and the whole deal is re-evaluated. If it answers an open ask, that ask closes automatically.">
      <div className="space-y-3">
        <textarea className="input min-h-[110px]" placeholder={'e.g. "Anthony: Confirmed in prod config — inference runs in Canada."'} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="From" help="Who said it. A confirmation from a topic's owner counts as verified.">
            <input className="input" value={author} onChange={(e) => setAuthor(e.target.value)} placeholder="e.g. Anthony" />
          </Field>
          <Field label="Date" help="When it was said. Newer sources win over older ones of the same authority.">
            <input className="input" type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
          </Field>
        </div>
        <ErrorNote error={m.error} />
        <Button variant="primary" size="sm" disabled={!text.trim()} loading={m.isPending} onClick={() => m.mutate()}>Add & analyse</Button>
      </div>
    </Card>
  );
}

function DocDrawer({ id, onClose, caseId }: { id: number | null; onClose: () => void; caseId: string }) {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["doc", id], queryFn: () => api(`/documents/${id}`), enabled: !!id });
  const [tags, setTags] = useState<any>(null);
  const d = data?.document;
  const cur = tags || (d && { doc_type: d.doc_type || "other", scope: d.scope || "unknown", scope_customer: d.scope_customer || "", as_of: d.as_of_text || "", author: d.author || "" });
  const save = useMutation({
    mutationFn: () => patch(`/documents/${id}/tags`, cur),
    onSuccess: () => { setTags(null); onClose(); qc.invalidateQueries({ queryKey: ["documents", caseId] }); qc.invalidateQueries({ queryKey: ["overview", caseId] }); },
  });
  const claimsBySeg: Record<number, any[]> = {};
  data?.claims?.forEach((c: any) => (claimsBySeg[c.segment_id] ||= []).push(c));
  const reqBySeg: Record<number, any[]> = {};
  data?.requirements?.forEach((r: any) => (reqBySeg[r.segment_id] ||= []).push(r));

  return (
    <Drawer open={!!id} onClose={() => { setTags(null); onClose(); }} wide title={d ? basename(d.filename) : "Source"}>
      {isLoading || !d ? <Spinner /> : (
        <div className="space-y-5">
          <Card title="Classification" help="Suggested by AI from the content (filenames are only hints). Correct it if it's wrong — your tags always win and the deal is re-analysed.">
            {d.rationale && <p className="mb-3 text-xs text-slate-500">AI rationale: {d.rationale}</p>}
            {d.meta?.note && <p className="mb-3 text-xs text-indigo-700">{d.meta.note}</p>}
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Type" help={DOC_TYPE_INFO[cur.doc_type]?.help}>
                <select className="input" value={cur.doc_type} onChange={(e) => setTags({ ...cur, doc_type: e.target.value })}>
                  {Object.entries(DOC_TYPE_INFO).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                </select>
              </Field>
              <Field label="Scope" help={SCOPE_INFO[cur.scope]?.help}>
                <select className="input" value={cur.scope} onChange={(e) => setTags({ ...cur, scope: e.target.value })}>
                  {Object.entries(SCOPE_INFO).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                </select>
              </Field>
              {cur.scope === "other_customer" && (
                <Field label="Which customer"><input className="input" value={cur.scope_customer || ""} onChange={(e) => setTags({ ...cur, scope_customer: e.target.value })} /></Field>
              )}
              <Field label="As of" help="Date of the information. Used for freshness.">
                <input className="input" value={cur.as_of || ""} placeholder="YYYY-MM-DD" onChange={(e) => setTags({ ...cur, as_of: e.target.value })} />
              </Field>
              <Field label="Author"><input className="input" value={cur.author || ""} onChange={(e) => setTags({ ...cur, author: e.target.value })} /></Field>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button size="sm" variant="primary" disabled={!tags || d.status === "duplicate"} loading={save.isPending} onClick={() => save.mutate()}
                tip="Save your tags and re-analyse this source">Save & re-analyse</Button>
              <Button size="sm" icon={<Download className="h-3.5 w-3.5" />} onClick={() => download(`/documents/${d.id}/file`, basename(d.filename))}>Original</Button>
            </div>
            <ErrorNote error={save.error} />
          </Card>

          <PromoteCard d={d} caseId={caseId} facts={data.promotable || []} />

          <section>
            <h3 className="label">Content & what was extracted <InfoTip content="Each line of the source, with the claims (facts about our service) or requirements (customer asks) extracted from it. Claims must quote the source verbatim, or they're discarded." /></h3>
            {!data.segments.length ? <Empty>No text.</Empty> : (
              <ol className="space-y-1.5">
                {data.segments.map((s: any) => (
                  <li key={s.id} className="rounded border border-slate-100 px-2.5 py-1.5 text-sm">
                    <p className="whitespace-pre-wrap text-slate-700">{s.text}</p>
                    {claimsBySeg[s.id]?.map((c: any) => (
                      <div key={c.id} className="mt-1 flex flex-wrap items-center gap-1.5 text-xs">
                        <Badge tone={CERTAINTY_INFO[c.certainty]?.tone} tip={CERTAINTY_INFO[c.certainty]?.help}>{CERTAINTY_INFO[c.certainty]?.label}</Badge>
                        <Tip content={`Topic: ${c.topic} · normalised value: ${c.value_norm || "—"} · scope: ${c.scope}`}>
                          <span className="font-mono text-slate-500">{c.topic}</span>
                        </Tip>
                        <span className="text-slate-600">{c.value_text}</span>
                      </div>
                    ))}
                    {reqBySeg[s.id]?.map((r: any) => (
                      <div key={r.id} className="mt-1 text-xs text-indigo-700">→ requirement {r.external_id.startsWith("ASK-") ? "" : r.external_id}: {r.is_template ? "placeholder (no question text)" : r.text.slice(0, 120)}</div>
                    ))}
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      )}
    </Drawer>
  );
}
