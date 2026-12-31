"use client";

import { ShieldCheck } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";

const PERMISSION_ROWS = [
  {
    action: "Connect organization integration",
    admin: "Yes",
    owner: "No (unless delegated)",
    member: "No",
    incoming: "No",
  },
  {
    action: "Select project sources",
    admin: "Policy-level",
    owner: "Yes (within granted access)",
    member: "No",
    incoming: "No",
  },
  {
    action: "View project knowledge",
    admin: "If granted",
    owner: "Yes",
    member: "Yes (if project member)",
    incoming: "Yes (after access granted)",
  },
  {
    action: "Initiate handover",
    admin: "If policy allows",
    owner: "Yes",
    member: "For self or if delegated",
    incoming: "No",
  },
  {
    action: "Review / approve handover",
    admin: "If delegated",
    owner: "Yes",
    member: "Can review own context",
    incoming: "Can acknowledge / ask",
  },
  {
    action: "Correct extracted knowledge",
    admin: "Admin-level",
    owner: "Yes",
    member: "Suggest / correct if permitted",
    incoming: "Suggest corrections if allowed",
  },
];

export default function SettingsPage() {
  const { activeRole, auditLog } = useWorkspace();

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h1 className="text-xl font-bold text-slate-900">
              Settings, Permissions & Audit Trail
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Role-based and project-scoped access model. Source-platform
              permissions remain authoritative.
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-teal-800">
            <ShieldCheck className="h-3.5 w-3.5" />
            Active perspective: {activeRole}
          </span>
        </div>
      </div>

      {/* Permissions Matrix (Section 9) */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-sm font-semibold text-slate-900">
            Access & Authorization Matrix
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-5 py-3 font-semibold">Action</th>
                <th className="px-4 py-3 font-semibold">Org Admin</th>
                <th className="px-4 py-3 font-semibold">Project Owner</th>
                <th className="px-4 py-3 font-semibold">Team Member</th>
                <th className="px-4 py-3 font-semibold">Incoming Employee</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {PERMISSION_ROWS.map((row) => (
                <tr key={row.action}>
                  <td className="px-5 py-3 font-medium text-slate-900">
                    {row.action}
                  </td>
                  <td className="px-4 py-3">{row.admin}</td>
                  <td className="px-4 py-3">{row.owner}</td>
                  <td className="px-4 py-3">{row.member}</td>
                  <td className="px-4 py-3">{row.incoming}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Audit Trail */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="text-sm font-semibold text-slate-900">
            Recent Audit Trail ({auditLog.length} events)
          </h2>
        </div>
        <div className="divide-y divide-slate-100">
          {auditLog.map((entry) => (
            <div
              key={entry.id}
              className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-xs"
            >
              <div>
                <span className="font-semibold text-slate-900">
                  {entry.actor}
                </span>{" "}
                <span className="text-slate-600">{entry.action}</span>{" "}
                <span className="font-medium text-teal-800">
                  {entry.target}
                </span>
              </div>
              <div className="text-slate-500">
                {entry.scope} · {entry.timestamp}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
