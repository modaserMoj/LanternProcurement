// Labels, colours and plain-language explanations used for badges and tooltips.

export const STATE_INFO: Record<string, { label: string; tone: string; help: string }> = {
  SUPPORTED: { label: "Supported", tone: "green", help: "Backed by evidence or confirmed by the accountable owner. Ready to answer." },
  SUPPORTED_UNVERIFIED: {
    label: "Unverified",
    tone: "teal",
    help: "An answer exists, but it relies on a draft, hedged or generic source. Verify with the owner before sending.",
  },
  CONFLICTING: { label: "Conflicting", tone: "orange", help: "Sources of equal authority disagree. The owner must decide which is right." },
  UNKNOWN: { label: "Unknown", tone: "slate", help: "No admissible source yet. Someone internal needs to provide one." },
  BLOCKED: {
    label: "Blocked",
    tone: "red",
    help: "Evidence is missing or expired, a source states an explicit gap, or it depends on something unresolved.",
  },
  WAITING_ON_CUSTOMER: { label: "Waiting on customer", tone: "blue", help: "Depends on a customer decision or confirmation." },
  REQUIREMENT_UNDEFINED: {
    label: "Question missing",
    tone: "purple",
    help: "Placeholder row: the customer has not supplied the actual question text, so it cannot be answered.",
  },
  PENDING: { label: "Pending", tone: "slate", help: "Not analysed yet." },
};

export const STATE_ORDER = [
  "BLOCKED", "CONFLICTING", "UNKNOWN", "WAITING_ON_CUSTOMER", "REQUIREMENT_UNDEFINED", "SUPPORTED_UNVERIFIED", "SUPPORTED",
];

export const TONES: Record<string, string> = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  teal: "bg-teal-50 text-teal-700 ring-teal-200",
  orange: "bg-amber-50 text-amber-800 ring-amber-200",
  slate: "bg-slate-100 text-slate-600 ring-slate-200",
  red: "bg-rose-50 text-rose-700 ring-rose-200",
  blue: "bg-sky-50 text-sky-700 ring-sky-200",
  purple: "bg-violet-50 text-violet-700 ring-violet-200",
  indigo: "bg-indigo-50 text-indigo-700 ring-indigo-200",
};

export const BAR: Record<string, string> = {
  green: "bg-emerald-500", teal: "bg-teal-400", orange: "bg-amber-400", slate: "bg-slate-300",
  red: "bg-rose-500", blue: "bg-sky-400", purple: "bg-violet-400",
};

export const KIND_INFO: Record<string, { label: string; help: string }> = {
  quick: { label: "Answer now", help: "An admissible source exists — a draft answer can be approved." },
  research: { label: "Needs research", help: "Send the customer an acknowledgement and ask the internal owner." },
  customer: { label: "Customer input", help: "The customer must decide or supply something before this can be answered." },
};

export const DOC_TYPE_INFO: Record<string, { label: string; help: string }> = {
  customer_request: { label: "Customer request", help: "Written by the customer. Creates requirements." },
  questionnaire: { label: "Questionnaire", help: "Customer's question list. Rows become requirements; any draft answers are low-authority claims." },
  internal_message: { label: "Internal message", help: "Chat or email between our staff. Newer than docs, but often needs verification." },
  customer_config_draft: { label: "Customer config (draft)", help: "Proposed configuration for this customer. 'Intended', not proof of what is deployed." },
  generic_product_doc: { label: "Generic product doc", help: "Platform-wide documentation. Valid for platform facts, not for this customer's configuration." },
  prior_customer_answer: { label: "Prior customer", help: "Another customer's answers. Context and reuse only, never evidence for this deal." },
  evidence: { label: "Evidence", help: "Formal evidence: audit reports, certificates, test reports. Highest authority while valid." },
  reference_guidance: { label: "Reference guidance", help: "General guidance about reviews. No facts extracted." },
  people_directory: { label: "People directory", help: "Ownership list. No facts extracted." },
  other: { label: "Other", help: "Anything else." },
};

export const SCOPE_INFO: Record<string, { label: string; help: string }> = {
  this_customer: { label: "This customer", help: "Specifically about this deal." },
  generic: { label: "Generic / company", help: "Applies to the whole platform or company, not this customer's configuration." },
  other_customer: { label: "Other customer", help: "About a different customer. Never used as evidence here." },
  unknown: { label: "Unknown", help: "Scope unclear — review it." },
};

export const CERTAINTY_INFO: Record<string, { label: string; tone: string; help: string }> = {
  confirmed: { label: "Confirmed", tone: "green", help: "Stated as fact or explicitly confirmed." },
  intended: { label: "Intended", tone: "teal", help: "Planned/proposed/draft — not proof of deployed state." },
  hedged: { label: "Hedged", tone: "orange", help: "'Should', 'probably', '?', or 'verify'." },
  question: { label: "Question", tone: "slate", help: "Only asks a question; not a statement." },
  gap: { label: "Gap", tone: "red", help: "The source says something is missing, pending, not final or not approved." },
};

export const OUTBOX_INFO: Record<string, { label: string; help: string }> = {
  internal_ask: { label: "Internal ask", help: "Batched questions for one colleague. Paste into Slack/email." },
  customer_question: { label: "Customer request", help: "Questions or decisions the customer must provide." },
  acknowledgement: { label: "Acknowledgement", help: "Tells the customer which items you are confirming internally." },
  answer_package: { label: "Answer package", help: "All approved answers not yet sent, grouped by review track. Appears once you approve at least one answer." },
};

export const STAGE_INFO: Record<string, { label: string; help: string }> = {
  not_started: { label: "Not started", help: "No requirements yet." },
  gathering: { label: "Gathering", help: "Some requirements still need research or customer input." },
  ready_to_submit: { label: "Ready to submit", help: "Every requirement in this track can be answered now (computed)." },
  approved_internally: { label: "Approved internally", help: "Set manually." },
  submitted: { label: "Submitted", help: "Set manually once sent to the customer." },
  customer_follow_up: { label: "Customer follow-up", help: "Customer asked follow-up questions." },
  approved: { label: "Approved", help: "Customer approved this review." },
  approved_with_conditions: { label: "Approved w/ conditions", help: "Approved with promises to track." },
  rejected: { label: "Rejected", help: "Customer rejected this review." },
};

export const DEAL_STATUS: Record<string, { label: string; tone: string; help: string }> = {
  active: { label: "Active", tone: "green", help: "On track." },
  at_risk: { label: "At risk", tone: "red", help: "Target date at risk: blockers, expired evidence or date passed." },
  on_hold: { label: "On hold", tone: "slate", help: "Paused." },
  won: { label: "Won", tone: "indigo", help: "Vendor approved and contracted." },
  lost: { label: "Lost", tone: "slate", help: "Deal lost." },
};

export const LIFECYCLE: Record<string, { label: string; help: string }> = {
  in_progress: { label: "In progress", help: "Reviews ongoing." },
  completed: { label: "Completed", help: "All reviews done. Reverts automatically if the customer sends new requirements." },
  final_approved: { label: "Final approved", help: "Locked. Later changes become post-approval obligations." },
};

export function fmtDate(d?: string | null) {
  if (!d) return "—";
  const x = new Date(d);
  return isNaN(+x) ? d : x.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function fmtDateTime(d?: string | null) {
  if (!d) return "—";
  const x = new Date(d);
  return isNaN(+x) ? d : x.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function basename(p: string) {
  return (p || "").split(/[\\/]/).pop() || p;
}
