"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeftRight, CheckCircle2, HelpCircle } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { EvidenceBadge } from "@/components/EvidenceBadge";
import { SourcePill } from "@/components/SourcePill";

export default function PeoplePage() {
  const { people, projects } = useWorkspace();
  const [selectedPersonId, setSelectedPersonId] = useState<string>("maya");

  const person = people.find((p) => p.id === selectedPersonId) ?? people[0];

  const assignedTasks = projects.flatMap((proj) =>
    proj.tasks
      .filter((t) => t.assigneeId === person.id)
      .map((t) => ({ ...t, projectName: proj.name }))
  );

  const relatedBlockers = projects.flatMap((proj) =>
    proj.blockers
      .filter((b) => b.ownerId === person.id)
      .map((b) => ({ ...b, projectName: proj.name }))
  );

  const relatedDecisions = projects.flatMap((proj) =>
    proj.decisions
      .filter((d) => d.participants.includes(person.name))
      .map((d) => ({ ...d, projectName: proj.name }))
  );

  const relatedDeps = projects.flatMap((proj) =>
    proj.dependencies
      .filter((d) => d.ownerId === person.id)
      .map((d) => ({ ...d, projectName: proj.name }))
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200 bg-white p-6 shadow-2xs sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-slate-900">
            People & Responsibilities
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Inspect an employee’s source-linked tasks, decisions, blockers, and
            inferred ownership without reducing the wider project knowledge base.
          </p>
        </div>
        <Link
          href="/handovers"
          className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2 text-sm font-medium text-white hover:bg-teal-800"
        >
          <ArrowLeftRight className="h-4 w-4" />
          Initiate Handover
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-4">
        {/* Member List */}
        <div className="space-y-2 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Team Members
          </h2>
          <div className="mt-2 space-y-1.5">
            {people.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setSelectedPersonId(p.id)}
                className={`flex w-full items-center gap-3 rounded-lg p-2.5 text-left transition ${
                  p.id === person.id
                    ? "bg-teal-50 ring-1 ring-teal-300"
                    : "hover:bg-slate-50"
                }`}
              >
                <div
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-bold ${p.avatarColor}`}
                >
                  {p.initials}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-semibold text-slate-900">
                    {p.name}
                  </div>
                  <div className="truncate text-xs text-slate-500">
                    {p.roleTitle}
                  </div>
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Responsibility Detail */}
        <div className="space-y-5 lg:col-span-3">
          {/* Profile Card */}
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
            <div className="flex items-center gap-3.5">
              <div
                className={`flex h-12 w-12 items-center justify-center rounded-full text-base font-bold ${person.avatarColor}`}
              >
                {person.initials}
              </div>
              <div>
                <h2 className="text-lg font-bold text-slate-900">
                  {person.name}
                </h2>
                <p className="text-xs text-slate-600">
                  {person.roleTitle} · {person.projectRole}
                </p>
              </div>
            </div>
            {person.transitionStatus && (
              <span className="rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-800">
                Status: {person.transitionStatus}
              </span>
            )}
          </div>

          {/* Ambiguous / Inferred Ownership */}
          {person.ambiguousItems.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
                <HelpCircle className="h-4 w-4" />
                Ambiguous or Inferred Ownership (Needs Review)
              </div>
              <div className="mt-2.5 space-y-2">
                {person.ambiguousItems.map((item) => (
                  <div
                    key={item.id}
                    className="rounded-lg border border-amber-200 bg-white p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {item.description}
                      </span>
                      <EvidenceBadge label={item.label} />
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{item.reason}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Assigned Tasks */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
            <h3 className="text-sm font-semibold text-slate-900">
              Assigned Tasks ({assignedTasks.length})
            </h3>
            <div className="mt-3 space-y-3">
              {assignedTasks.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No tasks currently assigned in connected trackers.
                </p>
              ) : (
                assignedTasks.map((t) => (
                  <div
                    key={t.id}
                    className="rounded-lg border border-slate-100 bg-slate-50 p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        <span className="mr-2 font-mono text-teal-800">
                          {t.key}
                        </span>
                        {t.title}
                      </span>
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 ring-1 ring-slate-200">
                          {t.status}
                        </span>
                        <EvidenceBadge label={t.label} />
                      </div>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{t.summary}</p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {t.sources.map((s) => (
                        <SourcePill key={s.id} source={s} />
                      ))}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Blockers & Dependencies */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
              <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                <AlertTriangle className="h-4 w-4 text-rose-600" />
                Associated Blockers ({relatedBlockers.length})
              </h3>
              <div className="mt-3 space-y-2.5">
                {relatedBlockers.length === 0 ? (
                  <p className="text-xs text-slate-500">None recorded.</p>
                ) : (
                  relatedBlockers.map((b) => (
                    <div
                      key={b.id}
                      className="rounded-lg border border-slate-100 bg-slate-50 p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-900">
                          {b.title}
                        </span>
                        <EvidenceBadge label={b.label} />
                      </div>
                      <p className="mt-1 text-xs text-slate-600">
                        {b.description}
                      </p>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
              <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                <CheckCircle2 className="h-4 w-4 text-teal-700" />
                Decisions & Dependencies ({relatedDecisions.length + relatedDeps.length})
              </h3>
              <div className="mt-3 space-y-2.5">
                {relatedDecisions.map((d) => (
                  <div
                    key={d.id}
                    className="rounded-lg border border-slate-100 bg-slate-50 p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {d.statement}
                      </span>
                      <EvidenceBadge label={d.label} />
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{d.rationale}</p>
                  </div>
                ))}
                {relatedDeps.map((dep) => (
                  <div
                    key={dep.id}
                    className="rounded-lg border border-slate-100 bg-slate-50 p-3"
                  >
                    <div className="text-xs font-semibold text-slate-900">
                      {dep.upstream} → {dep.downstream}
                    </div>
                    <p className="mt-1 text-xs text-slate-600">
                      {dep.relationship}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
