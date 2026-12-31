"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeftRight,
  CheckCircle2,
  Clock,
  GitBranch,
  MessageSquareText,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { EvidenceBadge } from "@/components/EvidenceBadge";
import { SourcePill } from "@/components/SourcePill";

type TabKey =
  | "overview"
  | "tasks"
  | "decisions"
  | "blockers"
  | "dependencies"
  | "timeline"
  | "sources";

const TABS: { key: TabKey; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "tasks", label: "Tasks" },
  { key: "decisions", label: "Decisions" },
  { key: "blockers", label: "Blockers & risks" },
  { key: "dependencies", label: "Dependencies" },
  { key: "timeline", label: "Timeline" },
  { key: "sources", label: "Sources" },
];

export default function ProjectsPage() {
  const {
    projects,
    people,
    activeProjectId,
    setActiveProjectId,
    triggerSync,
  } = useWorkspace();
  const [activeTab, setActiveTab] = useState<TabKey>("overview");

  const project =
    projects.find((p) => p.id === activeProjectId) ?? projects[0];

  const completedCount = project.tasks.filter((t) => t.status === "Done").length;
  const inProgressCount = project.tasks.filter(
    (t) => t.status === "In Progress"
  ).length;
  const pendingCount = project.tasks.filter(
    (t) => t.status === "Pending"
  ).length;
  const blockedCount = project.tasks.filter(
    (t) => t.status === "Blocked"
  ).length;

  const projectMembers = people.filter((p) =>
    project.teamIds.includes(p.id)
  );

  return (
    <div className="space-y-6">
      {/* Project Selector & Header */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-2xs">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-start">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-3">
              <select
                value={project.id}
                onChange={(e) => setActiveProjectId(e.target.value)}
                className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-lg font-bold text-slate-900 focus:border-teal-600 focus:outline-none"
                aria-label="Select project"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800">
                {project.status}
              </span>
            </div>
            <p className="max-w-2xl text-sm text-slate-600">
              {project.description}
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" />
                Last knowledge update: {project.lastUpdated}
              </span>
              <span>·</span>
              <span className="inline-flex items-center gap-1 text-emerald-700">
                <ShieldCheck className="h-3.5 w-3.5" />
                {project.sources.length} authorized sources connected
              </span>
            </div>
          </div>

          {/* Primary Actions */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => triggerSync(project.id)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Sync
            </button>
            <Link
              href="/ask"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
            >
              <MessageSquareText className="h-3.5 w-3.5 text-teal-700" />
              Ask Project Assistant
            </Link>
            <Link
              href="/handovers"
              className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-teal-800"
            >
              <ArrowLeftRight className="h-3.5 w-3.5" />
              Generate Handover
            </Link>
          </div>
        </div>

        {/* Status Summary Strip */}
        <div className="mt-5 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 sm:grid-cols-4">
          <div className="rounded-lg bg-emerald-50/70 p-3">
            <div className="text-xs font-medium text-emerald-800">Completed</div>
            <div className="mt-0.5 text-xl font-bold text-emerald-950">
              {completedCount}
            </div>
          </div>
          <div className="rounded-lg bg-sky-50/70 p-3">
            <div className="text-xs font-medium text-sky-800">In Progress</div>
            <div className="mt-0.5 text-xl font-bold text-sky-950">
              {inProgressCount}
            </div>
          </div>
          <div className="rounded-lg bg-slate-100 p-3">
            <div className="text-xs font-medium text-slate-700">Pending</div>
            <div className="mt-0.5 text-xl font-bold text-slate-900">
              {pendingCount}
            </div>
          </div>
          <div className="rounded-lg bg-rose-50/70 p-3">
            <div className="text-xs font-medium text-rose-800">Blocked</div>
            <div className="mt-0.5 text-xl font-bold text-rose-950">
              {blockedCount}
            </div>
          </div>
        </div>
      </div>

      {/* Knowledge Tabs */}
      <div className="flex gap-1 overflow-x-auto border-b border-slate-200 pb-px">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            onClick={() => setActiveTab(tab.key)}
            className={`whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium transition ${
              activeTab === tab.key
                ? "border-teal-700 text-teal-800"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab Content + Team Panel */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {activeTab === "overview" && (
            <>
              {/* Active Blockers */}
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-slate-900">
                    Active Blockers & Risks
                  </h2>
                  <button
                    type="button"
                    onClick={() => setActiveTab("blockers")}
                    className="text-xs font-medium text-teal-700 hover:underline"
                  >
                    View all
                  </button>
                </div>
                <div className="mt-3 space-y-3">
                  {project.blockers.length === 0 ? (
                    <p className="text-sm text-slate-500">
                      No active blockers recorded.
                    </p>
                  ) : (
                    project.blockers.map((blk) => (
                      <div
                        key={blk.id}
                        className="rounded-lg border border-slate-100 bg-slate-50 p-3.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                            <AlertTriangle className="h-4 w-4 text-rose-600" />
                            {blk.title}
                          </span>
                          <EvidenceBadge label={blk.label} />
                        </div>
                        <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                          {blk.description}
                        </p>
                        <div className="mt-2.5 flex flex-wrap gap-2">
                          {blk.sources.map((src) => (
                            <SourcePill key={src.id} source={src} />
                          ))}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Recent Decisions */}
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
                <h2 className="text-sm font-semibold text-slate-900">
                  Recent Decisions
                </h2>
                <div className="mt-3 space-y-3">
                  {project.decisions.length === 0 ? (
                    <p className="text-sm text-slate-500">
                      No recorded decisions yet.
                    </p>
                  ) : (
                    project.decisions.map((dec) => (
                      <div
                        key={dec.id}
                        className="rounded-lg border border-slate-100 bg-slate-50 p-3.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-sm font-semibold text-slate-900">
                            {dec.statement}
                          </span>
                          <EvidenceBadge label={dec.label} />
                        </div>
                        <p className="mt-1 text-xs text-slate-600">
                          {dec.rationale}
                        </p>
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          {dec.sources.map((src) => (
                            <SourcePill key={src.id} source={src} />
                          ))}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </>
          )}

          {activeTab === "tasks" && (
            <div className="space-y-3">
              {project.tasks.map((task) => {
                const assignee = people.find((p) => p.id === task.assigneeId);
                return (
                  <div
                    key={task.id}
                    className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-700">
                          {task.key}
                        </span>
                        <h3 className="text-sm font-semibold text-slate-900">
                          {task.title}
                        </h3>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                          {task.status}
                        </span>
                        <EvidenceBadge label={task.label} />
                      </div>
                    </div>
                    <p className="mt-2 text-xs text-slate-600">{task.summary}</p>
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs text-slate-500">
                      <span>
                        Owner: <strong className="text-slate-700">{assignee?.name ?? "Unassigned"}</strong> · Due {task.dueDate}
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {task.sources.map((s) => (
                          <SourcePill key={s.id} source={s} />
                        ))}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {activeTab === "decisions" && (
            <div className="space-y-3">
              {project.decisions.map((dec) => (
                <div
                  key={dec.id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-slate-900">
                      {dec.statement}
                    </h3>
                    <EvidenceBadge label={dec.label} />
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                    <strong>Rationale:</strong> {dec.rationale}
                  </p>
                  <div className="mt-2 text-xs text-slate-500">
                    {dec.date} · Participants: {dec.participants.join(", ")}
                  </div>
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    {dec.sources.map((s) => (
                      <SourcePill key={s.id} source={s} />
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}

          {activeTab === "blockers" && (
            <div className="space-y-3">
              {project.blockers.map((blk) => {
                const owner = people.find((p) => p.id === blk.ownerId);
                return (
                  <div
                    key={blk.id}
                    className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-sm font-semibold text-slate-900">
                        {blk.title}
                      </h3>
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">
                          {blk.impact} Impact
                        </span>
                        <EvidenceBadge label={blk.label} />
                      </div>
                    </div>
                    <p className="mt-1.5 text-xs text-slate-600">
                      {blk.description}
                    </p>
                    <div className="mt-2 text-xs text-slate-500">
                      Owner: {owner?.name ?? "Unassigned"} · First observed{" "}
                      {blk.firstObserved} · Last observed {blk.lastObserved}
                    </div>
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      {blk.sources.map((s) => (
                        <SourcePill key={s.id} source={s} />
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {activeTab === "dependencies" && (
            <div className="space-y-3">
              {project.dependencies.length === 0 ? (
                <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
                  No cross-team dependencies recorded for this project.
                </div>
              ) : (
                project.dependencies.map((dep) => {
                  const owner = people.find((p) => p.id === dep.ownerId);
                  return (
                    <div
                      key={dep.id}
                      className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                          <GitBranch className="h-4 w-4 text-teal-700" />
                          <span>{dep.upstream}</span>
                          <span className="text-slate-400">→</span>
                          <span>{dep.downstream}</span>
                        </div>
                        <EvidenceBadge label={dep.label} />
                      </div>
                      <p className="mt-1.5 text-xs text-slate-600">
                        {dep.relationship} (Owner: {owner?.name ?? "Unassigned"})
                      </p>
                      <div className="mt-2.5 flex flex-wrap gap-2">
                        {dep.sources.map((s) => (
                          <SourcePill key={s.id} source={s} />
                        ))}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}

          {activeTab === "timeline" && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
              <h2 className="text-sm font-semibold text-slate-900">
                Chronological Project Knowledge Timeline
              </h2>
              <div className="mt-4 space-y-4 border-l-2 border-slate-200 pl-4">
                {project.timeline.map((ev) => (
                  <div key={ev.id} className="relative">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-500">
                        {ev.timestamp} · {ev.platform} · {ev.actor}
                      </span>
                      <EvidenceBadge label={ev.label} />
                    </div>
                    <p className="mt-1 text-sm text-slate-800">{ev.summary}</p>
                    <div className="mt-2">
                      <SourcePill source={ev.sourceRef} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {activeTab === "sources" && (
            <div className="space-y-3">
              {project.sources.map((src) => (
                <div
                  key={src.platform}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900">
                        {src.platform}
                      </h3>
                      <p className="text-xs text-slate-600">{src.scopeName}</p>
                    </div>
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-800">
                      <CheckCircle2 className="h-3 w-3" />
                      {src.status}
                    </span>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-4 border-t border-slate-100 pt-2.5 text-xs text-slate-500">
                    <span>Last sync: {src.lastSync}</span>
                    <span>Records indexed: {src.recordsCount}</span>
                    <span>Scopes: {src.permissions}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right Sidebar: Team Panel */}
        <div className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
            <h2 className="text-sm font-semibold text-slate-900">
              Project Team & Responsibilities
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Click any member to inspect their responsibility view.
            </p>
            <div className="mt-4 space-y-2.5">
              {projectMembers.map((member) => (
                <Link
                  key={member.id}
                  href={`/people?member=${member.id}`}
                  className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 p-2.5 transition hover:border-teal-300"
                >
                  <div className="flex items-center gap-2.5">
                    <div
                      className={`flex h-8 w-8 items-center justify-center rounded-full text-xs font-bold ${member.avatarColor}`}
                    >
                      {member.initials}
                    </div>
                    <div>
                      <div className="text-xs font-semibold text-slate-900">
                        {member.name}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {member.roleTitle}
                      </div>
                    </div>
                  </div>
                  {member.transitionStatus &&
                    member.transitionStatus !== "Active" && (
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                        {member.transitionStatus}
                      </span>
                    )}
                </Link>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
