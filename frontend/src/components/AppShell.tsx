"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  ArrowLeftRight,
  Building2,
  CheckSquare,
  FolderKanban,
  Home,
  Layers,
  Menu,
  MessageSquareText,
  Plug,
  Settings,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { UserRole } from "@/types/contextbridge";

const NAV_ITEMS = [
  { href: "/", label: "Home / Overview", icon: Home },
  { href: "/projects", label: "Projects", icon: FolderKanban },
  { href: "/people", label: "People & responsibilities", icon: Users },
  { href: "/handovers", label: "Handovers", icon: ArrowLeftRight },
  { href: "/ask", label: "Ask ContextBridge", icon: MessageSquareText },
  { href: "/review", label: "Review queue", icon: CheckSquare, badgeKey: "review" as const },
  { href: "/integrations", label: "Integrations", icon: Plug },
  { href: "/settings", label: "Settings & access", icon: Settings },
];

const ROLES: UserRole[] = [
  "Project Owner",
  "Org Admin",
  "Incoming Employee",
  "Team Member",
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { organization, activeRole, setActiveRole, reviewItems } = useWorkspace();
  const [mobileOpen, setMobileOpen] = useState(false);

  const pendingReviews = reviewItems.filter(
    (item) => item.status === "Pending Review"
  ).length;

  const isActive = (href: string) => {
    if (href === "/") return pathname === "/";
    return pathname === href || pathname.startsWith(`${href}/`);
  };

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-slate-900 text-slate-100">
      <div>
        <div className="flex items-center gap-2.5 border-b border-slate-800 px-5 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-600 text-white shadow-sm">
            <Layers className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">
              ContextBridge
            </div>
            <div className="text-[11px] text-slate-400">
              Knowledge Continuity
            </div>
          </div>
        </div>

        <nav className="space-y-1 px-3 py-4">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = isActive(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition ${
                  active
                    ? "bg-teal-600/20 text-teal-300 ring-1 ring-teal-500/30"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </span>
                {item.badgeKey === "review" && pendingReviews > 0 && (
                  <span className="rounded-full bg-rose-500/20 px-2 py-0.5 text-xs font-semibold text-rose-300 ring-1 ring-rose-500/30">
                    {pendingReviews}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-slate-800 p-4">
        <div className="rounded-lg bg-slate-800/70 p-3 text-xs text-slate-300">
          <div className="flex items-center gap-1.5 font-semibold text-teal-300">
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>Static Sample Mode</span>
          </div>
          <p className="mt-1 leading-relaxed text-slate-400">
            All data is simulated locally. Read-only source principles enforced.
          </p>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 lg:block">
        <div className="sticky top-0 h-screen">{sidebarContent}</div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 w-64 max-w-[80vw]">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              className="absolute right-3 top-3 rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              aria-label="Close navigation"
            >
              <X className="h-5 w-5" />
            </button>
            {sidebarContent}
          </div>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white/95 px-4 py-3 backdrop-blur-xs sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-slate-200 p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700">
              <Building2 className="h-3.5 w-3.5 text-teal-700" />
              <span>{organization}</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-xs text-slate-600">
              <span className="hidden sm:inline">Viewing as:</span>
              <select
                value={activeRole}
                onChange={(e) => setActiveRole(e.target.value as UserRole)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800 shadow-2xs focus:border-teal-600 focus:outline-none"
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
