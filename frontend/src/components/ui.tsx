import * as RT from "@radix-ui/react-tooltip";
import { Info, Loader2, X } from "lucide-react";
import { ReactNode, useEffect } from "react";
import { STATE_INFO, TONES } from "../lib";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

export function Tip({ content, children, side = "top" }: { content: ReactNode; children: ReactNode; side?: "top" | "bottom" | "left" | "right" }) {
  if (!content) return <>{children}</>;
  return (
    <RT.Root delayDuration={200}>
      <RT.Trigger asChild>{children}</RT.Trigger>
      <RT.Portal>
        <RT.Content
          side={side}
          sideOffset={6}
          collisionPadding={12}
          className="z-[100] max-w-xs rounded-md bg-slate-900 px-2.5 py-1.5 text-xs leading-relaxed text-white shadow-lg"
        >
          {content}
          <RT.Arrow className="fill-slate-900" />
        </RT.Content>
      </RT.Portal>
    </RT.Root>
  );
}

export function InfoTip({ content }: { content: ReactNode }) {
  return (
    <Tip content={content}>
      <button type="button" aria-label="More info" className="focus-ring inline-flex rounded text-slate-400 hover:text-slate-600">
        <Info className="h-3.5 w-3.5" />
      </button>
    </Tip>
  );
}

export function Badge({ tone = "slate", children, tip, className }: { tone?: string; children: ReactNode; tip?: ReactNode; className?: string }) {
  const el = (
    <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", TONES[tone] || TONES.slate, className)}>
      {children}
    </span>
  );
  return tip ? <Tip content={tip}>{el}</Tip> : el;
}

export function StateBadge({ state }: { state: string }) {
  const s = STATE_INFO[state] || STATE_INFO.PENDING;
  return (
    <Badge tone={s.tone} tip={s.help}>
      {s.label}
    </Badge>
  );
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
  tip?: ReactNode;
  loading?: boolean;
  icon?: ReactNode;
};

export function Button({ variant = "secondary", size = "md", tip, loading, icon, className, children, disabled, ...rest }: BtnProps) {
  const styles = {
    primary: "bg-indigo-600 text-white hover:bg-indigo-700 disabled:bg-indigo-300",
    secondary: "bg-white text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50 disabled:text-slate-400",
    ghost: "text-slate-600 hover:bg-slate-100 disabled:text-slate-300",
    danger: "bg-rose-600 text-white hover:bg-rose-700",
  }[variant];
  const el = (
    <button
      {...rest}
      disabled={disabled || loading}
      className={cx(
        "focus-ring inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors disabled:cursor-not-allowed",
        size === "sm" ? "px-2.5 py-1 text-xs" : "px-3.5 py-2 text-sm",
        styles,
        className,
      )}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : icon}
      {children}
    </button>
  );
  return tip ? <Tip content={tip}>{el}</Tip> : el;
}

export function Card({ title, help, actions, children, className, bodyClass }: { title?: ReactNode; help?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; bodyClass?: string }) {
  return (
    <section className={cx("rounded-lg border border-slate-200 bg-white shadow-sm", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
          <h2 className="flex items-center gap-1.5 text-sm font-semibold text-slate-800">
            {title}
            {help && <InfoTip content={help} />}
          </h2>
          {actions}
        </header>
      )}
      <div className={cx("p-4", bodyClass)}>{children}</div>
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-sm text-slate-400">{children}</p>;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-slate-500">
      <Loader2 className="h-4 w-4 animate-spin" /> {label || "Loading…"}
    </div>
  );
}

export function ErrorNote({ error }: { error: any }) {
  if (!error) return null;
  return <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{String(error.message || error)}</div>;
}

export function Drawer({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-slate-900/30" onClick={onClose} />
      <aside className={cx("relative flex h-full w-full flex-col bg-white shadow-xl", wide ? "max-w-3xl" : "max-w-xl")} role="dialog" aria-modal>
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="min-w-0 text-base font-semibold text-slate-800">{title}</div>
          <Tip content="Close (Esc)">
            <button onClick={onClose} className="focus-ring rounded p-1 text-slate-500 hover:bg-slate-100" aria-label="Close">
              <X className="h-5 w-5" />
            </button>
          </Tip>
        </header>
        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
      </aside>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: ReactNode; tip?: string }[]; value: string; onChange: (k: string) => void }) {
  return (
    <div className="-mb-px flex gap-1 overflow-x-auto">
      {tabs.map((t) => (
        <Tip key={t.key} content={t.tip}>
          <button
            onClick={() => onChange(t.key)}
            className={cx(
              "focus-ring whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium",
              value === t.key ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-500 hover:text-slate-700",
            )}
          >
            {t.label}
          </button>
        </Tip>
      ))}
    </div>
  );
}

export function Field({ label, help, children }: { label: ReactNode; help?: ReactNode; children: ReactNode }) {
  return (
    <label className="block">
      <span className="label">
        {label}
        {help && <InfoTip content={help} />}
      </span>
      {children}
    </label>
  );
}

export function ProgressBar({ parts, total }: { parts: { value: number; className: string; label: string }[]; total: number }) {
  return (
    <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-100">
      {total > 0 &&
        parts.map((p, i) =>
          p.value > 0 ? (
            <Tip key={i} content={`${p.label}: ${p.value}`}>
              <div className={p.className} style={{ width: `${(p.value / total) * 100}%` }} />
            </Tip>
          ) : null,
        )}
    </div>
  );
}
