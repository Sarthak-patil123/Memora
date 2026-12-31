"use client";

import { useState } from "react";
import {
  ArrowLeftRight,
  CheckCircle2,
  Download,
  Edit3,
  Plus,
  Save,
  Share2,
  ShieldCheck,
} from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { EvidenceBadge } from "@/components/EvidenceBadge";
import { SourcePill } from "@/components/SourcePill";

export default function HandoversPage() {
  const {
    projects,
    people,
    handovers,
    createHandover,
    updateHandoverSection,
    approveHandover,
  } = useWorkspace();

  const [selectedId, setSelectedId] = useState<string>(handovers[0]?.id ?? "");
  const [showWizard, setShowWizard] = useState(false);

  // 7-step Transition Wizard state (Section 8.5)
  const [step, setStep] = useState<number>(1);
  const [transitionType, setTransitionType] = useState<
    "Permanent departure" | "Temporary leave"
  >("Permanent departure");
  const [projectId, setProjectId] = useState<string>(projects[0].id);
  const [departingId, setDepartingId] = useState<string>("maya");
  const [incomingId, setIncomingId] = useState<string>("david");

  // Editing state
  const [editingSectionId, setEditingSectionId] = useState<string | null>(null);
  const [draftText, setDraftText] = useState<string>("");

  const activeHandover =
    handovers.find((h) => h.id === selectedId) ?? handovers[0];

  const wizardProject = projects.find((p) => p.id === projectId) ?? projects[0];
  const wizardTasks = wizardProject.tasks.filter(
    (t) => t.assigneeId === departingId
  );

  const handleGenerate = () => {
    const created = createHandover({
      projectId,
      transitionType,
      departingPersonId: departingId,
      incomingPersonId: incomingId === "unassigned" ? null : incomingId,
    });
    setSelectedId(created.id);
    setShowWizard(false);
    setStep(1);
  };

  const handleExportMarkdown = () => {
    if (!activeHandover) return;
    const proj = projects.find((p) => p.id === activeHandover.projectId);
    const dep = people.find((p) => p.id === activeHandover.departingPersonId);
    const inc = people.find((p) => p.id === activeHandover.incomingPersonId);

    const md = [
      `# ContextBridge Handover: ${activeHandover.id}`,
      `- **Project:** ${proj?.name}`,
      `- **Transition Type:** ${activeHandover.transitionType}`,
      `- **Departing:** ${dep?.name}`,
      `- **Incoming:** ${inc?.name ?? "Not assigned yet"}`,
      `- **Status:** ${activeHandover.status}`,
      `- **Data Coverage:** ${activeHandover.coverageNote}`,
      "",
      ...activeHandover.sections.flatMap((s) => [
        `## ${s.title} [${s.label}]`,
        s.content,
        s.sources.length > 0
          ? `Sources: ${s.sources.map((src) => `${src.platform} (${src.title})`).join("; ")}`
          : "Sources: None attached",
        "",
      ]),
    ].join("\n");

    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${activeHandover.id.toLowerCase()}-handover.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200 bg-white p-6 shadow-2xs sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-slate-900">
            Transitions & Handover Review
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Generate employee-specific, evidence-backed handovers from shared
            project knowledge.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setShowWizard((v) => !v);
            setStep(1);
          }}
          className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2 text-sm font-medium text-white shadow-2xs hover:bg-teal-800"
        >
          <Plus className="h-4 w-4" />
          {showWizard ? "Close Wizard" : "Start a Transition"}
        </button>
      </div>

      {/* 7-Step Start a Transition Wizard (Section 8.5) */}
      {showWizard && (
        <div className="rounded-xl border border-teal-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
            <div>
              <span className="text-xs font-semibold uppercase tracking-wider text-teal-700">
                Step {step} of 5 · Guided Transition Setup
              </span>
              <h2 className="text-base font-bold text-slate-900">
                Start a Project Handover
              </h2>
            </div>
            <div className="flex gap-1.5">
              {[1, 2, 3, 4, 5].map((n) => (
                <span
                  key={n}
                  className={`h-2 w-8 rounded-full ${
                    n <= step ? "bg-teal-600" : "bg-slate-200"
                  }`}
                />
              ))}
            </div>
          </div>

          <div className="mt-5">
            {step === 1 && (
              <div className="space-y-3">
                <label className="block text-sm font-semibold text-slate-800">
                  1. Select transition type
                </label>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {(
                    ["Permanent departure", "Temporary leave"] as const
                  ).map((type) => (
                    <button
                      key={type}
                      type="button"
                      onClick={() => setTransitionType(type)}
                      className={`rounded-xl border p-4 text-left transition ${
                        transitionType === type
                          ? "border-teal-600 bg-teal-50/60 ring-1 ring-teal-600"
                          : "border-slate-200 hover:bg-slate-50"
                      }`}
                    >
                      <div className="text-sm font-semibold text-slate-900">
                        {type}
                      </div>
                      <p className="mt-1 text-xs text-slate-600">
                        {type === "Permanent departure"
                          ? "Full project transfer or role exit with complete context."
                          : "Time-boxed coverage for planned leave or absence."}
                      </p>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {step === 2 && (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-semibold text-slate-700">
                    2a. Select project
                  </label>
                  <select
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
                    className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700">
                    2b. Select departing / transitioning employee
                  </label>
                  <select
                    value={departingId}
                    onChange={(e) => setDepartingId(e.target.value)}
                    className="mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
                  >
                    {people.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.roleTitle})
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            {step === 3 && (
              <div className="space-y-2">
                <label className="block text-sm font-semibold text-slate-800">
                  3. Select incoming replacement (optional)
                </label>
                <select
                  value={incomingId}
                  onChange={(e) => setIncomingId(e.target.value)}
                  className="w-full max-w-md rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
                >
                  <option value="unassigned">Not assigned yet</option>
                  {people
                    .filter((p) => p.id !== departingId)
                    .map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.roleTitle})
                      </option>
                    ))}
                </select>
              </div>
            )}

            {step === 4 && (
              <div className="space-y-3">
                <h3 className="text-sm font-semibold text-slate-800">
                  4. Review scope & source coverage
                </h3>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700">
                  <div>
                    <strong>Project:</strong> {wizardProject.name}
                  </div>
                  <div className="mt-1">
                    <strong>Assigned tasks included:</strong>{" "}
                    {wizardTasks.length} task(s)
                  </div>
                  <div className="mt-1">
                    <strong>Authorized sources:</strong>{" "}
                    {wizardProject.sources
                      .map((s) => `${s.platform} (${s.recordsCount} records)`)
                      .join(" · ")}
                  </div>
                </div>
              </div>
            )}

            {step === 5 && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
                <div className="font-semibold">
                  Ready to generate evidence-aware handover draft
                </div>
                <p className="mt-1 text-xs">
                  ContextBridge will compile responsibilities, blockers,
                  decisions, and open questions with source citations for human
                  review before sharing.
                </p>
              </div>
            )}
          </div>

          <div className="mt-6 flex items-center justify-between border-t border-slate-100 pt-4">
            <button
              type="button"
              disabled={step === 1}
              onClick={() => setStep((s) => Math.max(1, s - 1))}
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 disabled:opacity-40"
            >
              Back
            </button>
            {step < 5 ? (
              <button
                type="button"
                onClick={() => setStep((s) => s + 1)}
                className="rounded-lg bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Continue
              </button>
            ) : (
              <button
                type="button"
                onClick={handleGenerate}
                className="rounded-lg bg-teal-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
              >
                Generate Handover Draft
              </button>
            )}
          </div>
        </div>
      )}

      {/* Handover List + Review Detail */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Left List */}
        <div className="space-y-2.5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Handovers ({handovers.length})
          </h2>
          {handovers.map((ho) => {
            const dep = people.find((p) => p.id === ho.departingPersonId);
            const inc = people.find((p) => p.id === ho.incomingPersonId);
            const proj = projects.find((p) => p.id === ho.projectId);
            const active = activeHandover?.id === ho.id;
            return (
              <button
                key={ho.id}
                type="button"
                onClick={() => setSelectedId(ho.id)}
                className={`w-full rounded-xl border p-4 text-left transition ${
                  active
                    ? "border-teal-600 bg-teal-50/40 ring-1 ring-teal-600"
                    : "border-slate-200 bg-white hover:border-slate-300"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs font-bold text-teal-800">
                    {ho.id}
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      ho.status === "Approved & Shared"
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {ho.status}
                  </span>
                </div>
                <div className="mt-1.5 flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                  <ArrowLeftRight className="h-3.5 w-3.5 text-slate-400" />
                  {dep?.name} → {inc?.name ?? "Unassigned"}
                </div>
                <div className="mt-1 text-xs text-slate-600">
                  {proj?.name} · {ho.transitionType}
                </div>
              </button>
            );
          })}
        </div>

        {/* Right: Evidence-aware Handover Review (Section 8.6) */}
        {activeHandover && (
          <div className="space-y-4 lg:col-span-2">
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-2xs">
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-sm font-bold text-teal-800">
                      {activeHandover.id}
                    </span>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                      {activeHandover.transitionType}
                    </span>
                  </div>
                  <h2 className="mt-1 text-lg font-bold text-slate-900">
                    {
                      people.find(
                        (p) => p.id === activeHandover.departingPersonId
                      )?.name
                    }{" "}
                    →{" "}
                    {people.find(
                      (p) => p.id === activeHandover.incomingPersonId
                    )?.name ?? "Not assigned yet"}
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Reviewer: {activeHandover.reviewerName} · Updated{" "}
                    {activeHandover.updatedAt}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleExportMarkdown}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Export Markdown
                  </button>
                  {activeHandover.status !== "Approved & Shared" ? (
                    <button
                      type="button"
                      onClick={() => approveHandover(activeHandover.id)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
                    >
                      <Share2 className="h-3.5 w-3.5" />
                      Approve & Share
                    </button>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approved & Shared
                    </span>
                  )}
                </div>
              </div>

              {/* Explicit Data Coverage Note */}
              <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-teal-700" />
                <div>
                  <span className="font-semibold text-slate-900">
                    Data Coverage Note:{" "}
                  </span>
                  {activeHandover.coverageNote}
                </div>
              </div>

              {/* Editable Handover Sections */}
              <div className="mt-5 space-y-4">
                {activeHandover.sections.map((section) => {
                  const isEditing = editingSectionId === section.id;
                  return (
                    <div
                      key={section.id}
                      className="rounded-xl border border-slate-200 p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h3 className="text-sm font-semibold text-slate-900">
                          {section.title}
                        </h3>
                        <div className="flex items-center gap-2">
                          <EvidenceBadge label={section.label} />
                          {!isEditing ? (
                            <button
                              type="button"
                              onClick={() => {
                                setEditingSectionId(section.id);
                                setDraftText(section.content);
                              }}
                              className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-600 hover:bg-slate-50"
                            >
                              <Edit3 className="h-3 w-3" />
                              Edit
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => {
                                updateHandoverSection(
                                  activeHandover.id,
                                  section.id,
                                  draftText
                                );
                                setEditingSectionId(null);
                              }}
                              className="inline-flex items-center gap-1 rounded bg-teal-700 px-2 py-0.5 text-[11px] font-medium text-white hover:bg-teal-800"
                            >
                              <Save className="h-3 w-3" />
                              Save
                            </button>
                          )}
                        </div>
                      </div>

                      {isEditing ? (
                        <textarea
                          value={draftText}
                          onChange={(e) => setDraftText(e.target.value)}
                          rows={4}
                          className="mt-2.5 w-full rounded-lg border border-teal-300 p-2.5 text-sm text-slate-800 focus:outline-none"
                        />
                      ) : (
                        <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-slate-700">
                          {section.content}
                        </p>
                      )}

                      {section.sources.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-2.5">
                          {section.sources.map((src) => (
                            <SourcePill key={src.id} source={src} />
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
