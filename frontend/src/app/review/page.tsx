"use client";

import { useState } from "react";
import { CheckCircle2, Edit3, ShieldAlert } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { EvidenceBadge } from "@/components/EvidenceBadge";

export default function ReviewPage() {
  const { reviewItems, projects, resolveReviewItem } = useWorkspace();
  const [notes, setNotes] = useState<Record<string, string>>({});

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-2xs">
        <h1 className="text-xl font-bold text-slate-900">Review Queue</h1>
        <p className="mt-1 text-sm text-slate-600">
          Resolve conflicting updates, confirm uncertain facts, and record
          human corrections without erasing original source evidence.
        </p>
      </div>

      <div className="space-y-4">
        {reviewItems.map((item) => {
          const project = projects.find((p) => p.id === item.projectId);
          return (
            <div
              key={item.id}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                      {project?.name}
                    </span>
                    <span className="text-xs font-medium text-slate-500">
                      {item.category}
                    </span>
                  </div>
                  <h2 className="mt-1.5 flex items-center gap-2 text-base font-semibold text-slate-900">
                    <ShieldAlert className="h-4 w-4 text-amber-600" />
                    {item.title}
                  </h2>
                  <p className="mt-1 text-sm text-slate-600">
                    {item.description}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <EvidenceBadge label={item.label} />
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      item.status === "Pending Review"
                        ? "bg-amber-50 text-amber-800"
                        : "bg-emerald-50 text-emerald-800"
                    }`}
                  >
                    {item.status}
                  </span>
                </div>
              </div>

              {item.leftClaim && item.rightClaim && (
                <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                    <div className="text-xs font-semibold text-slate-700">
                      {item.leftClaim.source} · {item.leftClaim.author} (
                      {item.leftClaim.timestamp})
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
                      “{item.leftClaim.statement}”
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                    <div className="text-xs font-semibold text-slate-700">
                      {item.rightClaim.source} · {item.rightClaim.author} (
                      {item.rightClaim.timestamp})
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-800">
                      “{item.rightClaim.statement}”
                    </p>
                  </div>
                </div>
              )}

              {item.status === "Pending Review" ? (
                <div className="mt-4 flex flex-col gap-3 border-t border-slate-100 pt-4 sm:flex-row sm:items-center">
                  <input
                    type="text"
                    value={notes[item.id] ?? ""}
                    onChange={(e) =>
                      setNotes((prev) => ({
                        ...prev,
                        [item.id]: e.target.value,
                      }))
                    }
                    placeholder="Optional verification or correction note..."
                    className="flex-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs focus:border-teal-600 focus:outline-none"
                  />
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        resolveReviewItem(
                          item.id,
                          "Confirmed",
                          notes[item.id] || "Confirmed authoritative state."
                        )
                      }
                      className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Confirm Authoritative
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        resolveReviewItem(
                          item.id,
                          "Corrected",
                          notes[item.id] || "Corrected via human review."
                        )
                      }
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                      Record Correction
                    </button>
                  </div>
                </div>
              ) : (
                <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
                  <strong>Resolution recorded:</strong> {item.resolutionNote}{" "}
                  (Original source records preserved.)
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
