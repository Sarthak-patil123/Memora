"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  ArrowLeftRight,
  CheckCircle2,
  Clock,
  FolderKanban,
  Plug,
  ShieldAlert,
  Users,
} from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { EvidenceBadge } from "@/components/EvidenceBadge";

export default function HomePage() {
  const router = useRouter();
  const {
    projects,
    people,
    handovers,
    reviewItems,
    activeRole,
    setActiveProjectId,
  } = useWorkspace();

  const pendingReviews = reviewItems.filter(
    (r) => r.status === "Pending Review"
  );
  const delayedSources = projects.flatMap((p) =>
    p.sources
      .filter((s) => s.status !== "Connected")
      .map((s) => ({ projectName: p.name, projectId: p.id, ...s }))
  );

  const openProject = (id: string) => {
    setActiveProjectId(id);
    router.push("/projects");
  };

  return (
    <div className="space-y-6">
      {/* Header & Quick Actions */}
      <div className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200 bg-white p-6 shadow-2xs sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
            Organization Overview
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Project-centric knowledge continuity across meetings, task trackers,
            and team discussions.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            href="/handovers"
            className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2 text-sm font-medium text-white shadow-2xs transition hover:bg-teal-800"
          >
            <ArrowLeftRight className="h-4 w-4" />
            Start Handover
          </Link>
          {(activeRole === "Org Admin" || activeRole === "Project Owner") && (
            <Link
              href="/integrations"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
            >
              <Plug className="h-4 w-4 text-slate-500" />
              Integrations
            </Link>
          )}
        </div>
      </div>

      {/* Main Grid: Project Cards + Attention Panel */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Project Cards (2 cols) */}
        <div className="space-y-4 lg:col-span-2">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-500">
              <FolderKanban className="h-4 w-4" />
              Accessible Projects ({projects.length})
            </h2>
          </div>

          <div className="grid grid-cols-1 gap-4">
            {projects.map((project) => {
              const openBlockers = project.blockers.filter(
                (b) => b.status !== "Resolved"
              ).length;
              const statusColor =
                project.status === "Healthy"
                  ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                  : project.status === "Needs attention"
                  ? "bg-amber-50 text-amber-800 border-amber-200"
                  : "bg-sky-50 text-sky-800 border-sky-200";

              return (
                <div
                  key={project.id}
                  className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs transition hover:border-teal-300"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2.5">
                        <h3 className="text-base font-semibold text-slate-900">
                          {project.name}
                        </h3>
                        <span
                          className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${statusColor}`}
                        >
                          {project.status}
                        </span>
                      </div>
                      <p className="mt-1 text-sm text-slate-600">
                        {project.description}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => openProject(project.id)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-800 transition hover:bg-teal-50 hover:text-teal-800"
                    >
                      Open Workspace
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  <div className="mt-4 flex flex-wrap items-center gap-4 border-t border-slate-100 pt-3 text-xs text-slate-600">
                    <span className="inline-flex items-center gap-1.5">
                      <Users className="h-3.5 w-3.5 text-slate-400" />
                      {project.teamIds.length} members
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <Clock className="h-3.5 w-3.5 text-slate-400" />
                      Updated {project.lastUpdated}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1.5 font-medium ${
                        openBlockers > 0 ? "text-rose-700" : "text-emerald-700"
                      }`}
                    >
                      {openBlockers > 0 ? (
                        <AlertTriangle className="h-3.5 w-3.5" />
                      ) : (
                        <CheckCircle2 className="h-3.5 w-3.5" />
                      )}
                      {openBlockers} open blocker{openBlockers === 1 ? "" : "s"}
                    </span>
                    <span className="text-slate-400">
                      {project.sources.length} connected sources
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Attention Panel (1 col) */}
        <div className="space-y-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-500">
            <ShieldAlert className="h-4 w-4 text-amber-600" />
            Attention Panel
          </h2>

          {/* Pending Reviews */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                Conflicts & Unverified Items
              </h3>
              <Link
                href="/review"
                className="text-xs font-medium text-teal-700 hover:underline"
              >
                Review all ({pendingReviews.length})
              </Link>
            </div>
            <div className="mt-3 space-y-2.5">
              {pendingReviews.length === 0 ? (
                <p className="text-xs text-slate-500">
                  All flagged items have been reviewed.
                </p>
              ) : (
                pendingReviews.map((item) => (
                  <Link
                    key={item.id}
                    href="/review"
                    className="block rounded-lg border border-slate-100 bg-slate-50 p-3 transition hover:border-slate-300"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-800">
                        {item.title}
                      </span>
                      <EvidenceBadge label={item.label} />
                    </div>
                    <p className="mt-1 line-clamp-2 text-xs text-slate-600">
                      {item.description}
                    </p>
                  </Link>
                ))
              )}
            </div>
          </div>

          {/* Upcoming / Active Transitions */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                Active Transitions
              </h3>
              <Link
                href="/handovers"
                className="text-xs font-medium text-teal-700 hover:underline"
              >
                View handovers
              </Link>
            </div>
            <div className="mt-3 space-y-2.5">
              {handovers.map((ho) => {
                const dep = people.find((p) => p.id === ho.departingPersonId);
                const inc = people.find((p) => p.id === ho.incomingPersonId);
                const proj = projects.find((p) => p.id === ho.projectId);
                return (
                  <Link
                    key={ho.id}
                    href="/handovers"
                    className="block rounded-lg border border-slate-100 bg-slate-50 p-3 transition hover:border-slate-300"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {dep?.name} → {inc?.name ?? "Unassigned"}
                      </span>
                      <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                        {ho.status}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">
                      {proj?.name} · {ho.transitionType}
                    </p>
                  </Link>
                );
              })}
            </div>
          </div>

          {/* Stale Source Connections */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
            <h3 className="text-sm font-semibold text-slate-900">
              Integration Health
            </h3>
            {delayedSources.length === 0 ? (
              <p className="mt-2 flex items-center gap-1.5 text-xs text-emerald-700">
                <CheckCircle2 className="h-3.5 w-3.5" />
                All authorized project sources are syncing normally.
              </p>
            ) : (
              <div className="mt-2 space-y-2">
                {delayedSources.map((src, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900"
                  >
                    <div className="font-semibold">
                      {src.projectName} · {src.platform}
                    </div>
                    <div className="mt-0.5 text-amber-800">
                      {src.status} (Last sync: {src.lastSync})
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
