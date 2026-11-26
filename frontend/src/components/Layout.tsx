import { useQuery } from "@tanstack/react-query";
import { Briefcase, Inbox, Library, Menu, ShieldCheck, X } from "lucide-react";
import { ReactNode, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useUser } from "../user";
import { Badge, cx, Tip } from "./ui";

const NAV = [
  { to: "/", label: "Deals", icon: Briefcase, tip: "All procurement deals you can see. Admins see every deal; leads see their own." },
  { to: "/queue", label: "My queue", icon: Inbox, tip: "Everything waiting for your approval or action across your deals." },
  { to: "/library", label: "Company library", icon: Library, tip: "Shared evidence, people, product docs and previously approved answers — used by every deal." },
];

export default function Layout({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const { user, users, switchTo, isAdmin } = useUser();
  const nav = useNavigate();
  const { data: health } = useQuery({ queryKey: ["health"], queryFn: () => api("/health"), refetchInterval: 60_000 });

  const sidebar = (
    <nav className="flex flex-col gap-1 p-3">
      {NAV.map((n) => (
        <Tip key={n.to} content={n.tip} side="right">
          <NavLink
            to={n.to}
            end={n.to === "/"}
            onClick={() => setOpen(false)}
            className={({ isActive }) =>
              cx(
                "focus-ring flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium",
                isActive ? "bg-indigo-50 text-indigo-700" : "text-slate-600 hover:bg-slate-100",
              )
            }
          >
            <n.icon className="h-4 w-4" /> {n.label}
          </NavLink>
        </Tip>
      ))}
    </nav>
  );

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 flex h-14 items-center gap-3 border-b border-slate-200 bg-white px-4">
        <button className="focus-ring rounded p-1.5 text-slate-600 hover:bg-slate-100 md:hidden" onClick={() => setOpen(!open)} aria-label="Menu">
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
        <button onClick={() => nav("/")} className="focus-ring flex items-center gap-2 rounded font-semibold text-slate-800">
          <ShieldCheck className="h-5 w-5 text-indigo-600" />
          <span className="hidden sm:inline">Procurement Navigator</span>
        </button>
        <span className="hidden text-xs text-slate-400 lg:inline">Lantern AI · vendor onboarding</span>
        <div className="ml-auto flex items-center gap-2">
          {health && (
            <Tip
              content={
                health.llm_available
                  ? `LLM connected. Fast: ${health.model_fast}. Strong: ${health.model_strong}. "Today" = ${health.as_of}.`
                  : "No LLM key configured in .env — uploads will be stored and parsed, but classification/extraction will be marked 'needs review'."
              }
            >
              <span>
                <Badge tone={health.llm_available ? "green" : "orange"}>{health.llm_available ? "AI on" : "AI off"}</Badge>
              </span>
            </Tip>
          )}
          <Tip content="Prototype login: switch who you are viewing as. Permissions are enforced by the server.">
            <label className="flex items-center gap-1.5 text-xs text-slate-500">
              <span className="hidden sm:inline">Viewing as</span>
              <select
                className="focus-ring rounded-md border border-slate-300 bg-white py-1 pl-2 pr-7 text-sm text-slate-800"
                value={user?.id || ""}
                onChange={(e) => {
                  switchTo(Number(e.target.value));
                  nav("/");
                }}
              >
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} {u.role === "admin" ? "(admin)" : ""}
                  </option>
                ))}
              </select>
            </label>
          </Tip>
          {isAdmin && <Badge tone="indigo" tip="Admins see all deals, create deals and assign leads.">Admin</Badge>}
        </div>
      </header>
      <div className="flex">
        <aside className="sticky top-14 hidden h-[calc(100vh-3.5rem)] w-56 shrink-0 border-r border-slate-200 bg-white md:block">{sidebar}</aside>
        {open && (
          <div className="fixed inset-0 top-14 z-30 md:hidden">
            <div className="absolute inset-0 bg-slate-900/20" onClick={() => setOpen(false)} />
            <aside className="relative w-64 border-r border-slate-200 bg-white shadow-lg">{sidebar}</aside>
          </div>
        )}
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
