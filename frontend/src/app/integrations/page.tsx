"use client";

import { CheckCircle2, Lock, RefreshCw, ShieldAlert } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";

export default function IntegrationsPage() {
  const { projects, triggerSync } = useWorkspace();

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-2xs">
        <h1 className="text-xl font-bold text-slate-900">
          Platform Integrations
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Recommended initial stack: Google Meet (meetings) + Jira Cloud
          (tasks) + Slack (team discussions). Read-only least-privilege scopes
          are enforced by default; private DMs are excluded.
        </p>
      </div>

      {/* Connected Sources by Project */}
      <div className="space-y-4">
        {projects.map((project) => (
          <div
            key={project.id}
            className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  {project.name}
                </h2>
                <p className="text-xs text-slate-500">
                  Last project knowledge update: {project.lastUpdated}
                </p>
              </div>
              <button
                type="button"
                onClick={() => triggerSync(project.id)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Sync Project Sources
              </button>
            </div>

            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
              {project.sources.map((src) => (
                <div
                  key={src.platform}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-900">
                      {src.platform}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        src.status === "Connected"
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {src.status === "Connected" ? (
                        <CheckCircle2 className="h-3 w-3" />
                      ) : (
                        <ShieldAlert className="h-3 w-3" />
                      )}
                      {src.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs font-medium text-slate-700">
                    {src.scopeName}
                  </p>
                  <div className="mt-2 space-y-1 text-[11px] text-slate-500">
                    <div>Last sync: {src.lastSync}</div>
                    <div>Records: {src.recordsCount}</div>
                    <div className="flex items-center gap-1 text-slate-600">
                      <Lock className="h-3 w-3 shrink-0" />
                      <span className="truncate">{src.permissions}</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>

      {/* Planned Alternative Enterprise Environment */}
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Microsoft Teams (Planned Alternative Enterprise Integration)
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Alternative stack for organizations standardized on Microsoft 365
              + Jira Cloud, subject to Microsoft Graph permissions and
              administrator consent.
            </p>
          </div>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-600">
            Planned Alternative
          </span>
        </div>
      </div>
    </div>
  );
}
