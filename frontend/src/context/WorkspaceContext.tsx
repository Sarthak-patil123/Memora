"use client";

import React, { createContext, useContext, useState } from "react";
import {
  AuditEntry,
  Handover,
  Person,
  Project,
  ReviewItem,
  UserRole,
} from "@/types/contextbridge";
import {
  INITIAL_AUDIT_LOG,
  INITIAL_HANDOVERS,
  INITIAL_PEOPLE,
  INITIAL_PROJECTS,
  INITIAL_REVIEW_ITEMS,
  SOURCES_CATALOG,
} from "@/data/mockData";

interface WorkspaceContextValue {
  organization: string;
  activeRole: UserRole;
  setActiveRole: (role: UserRole) => void;
  projects: Project[];
  people: Person[];
  handovers: Handover[];
  reviewItems: ReviewItem[];
  auditLog: AuditEntry[];
  activeProjectId: string;
  setActiveProjectId: (id: string) => void;
  resolveReviewItem: (
    id: string,
    status: "Confirmed" | "Corrected",
    note: string
  ) => void;
  createHandover: (input: {
    projectId: string;
    transitionType: "Permanent departure" | "Temporary leave";
    departingPersonId: string;
    incomingPersonId: string | null;
  }) => Handover;
  updateHandoverSection: (
    handoverId: string,
    sectionId: string,
    content: string
  ) => void;
  approveHandover: (handoverId: string) => void;
  triggerSync: (projectId: string) => void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [activeRole, setActiveRole] = useState<UserRole>("Project Owner");
  const [projects, setProjects] = useState<Project[]>(INITIAL_PROJECTS);
  const [people] = useState<Person[]>(INITIAL_PEOPLE);
  const [handovers, setHandovers] = useState<Handover[]>(INITIAL_HANDOVERS);
  const [reviewItems, setReviewItems] =
    useState<ReviewItem[]>(INITIAL_REVIEW_ITEMS);
  const [auditLog, setAuditLog] = useState<AuditEntry[]>(INITIAL_AUDIT_LOG);
  const [activeProjectId, setActiveProjectId] = useState<string>(
    "e-commerce-platform"
  );

  const appendAudit = (action: string, target: string, scope: string) => {
    setAuditLog((prev) => [
      {
        id: `aud-${Date.now()}`,
        timestamp: "Just now",
        actor: `Current User (${activeRole})`,
        action,
        target,
        scope,
      },
      ...prev,
    ]);
  };

  const resolveReviewItem = (
    id: string,
    status: "Confirmed" | "Corrected",
    note: string
  ) => {
    setReviewItems((prev) =>
      prev.map((item) =>
        item.id === id
          ? {
              ...item,
              status,
              label: status === "Confirmed" ? "Confirmed" : "Confirmed",
              resolutionNote: note,
            }
          : item
      )
    );
    const target = reviewItems.find((r) => r.id === id);
    appendAudit(
      `${status} knowledge item`,
      target?.title ?? id,
      "Review Queue"
    );
  };

  const createHandover = (input: {
    projectId: string;
    transitionType: "Permanent departure" | "Temporary leave";
    departingPersonId: string;
    incomingPersonId: string | null;
  }): Handover => {
    const project = projects.find((p) => p.id === input.projectId) ?? projects[0];
    const departing = people.find((p) => p.id === input.departingPersonId);
    const incoming = input.incomingPersonId
      ? people.find((p) => p.id === input.incomingPersonId)
      : null;

    const assignedTasks = project.tasks.filter(
      (t) => t.assigneeId === input.departingPersonId
    );
    const activeBlockers = project.blockers.filter(
      (b) => b.ownerId === input.departingPersonId && b.status !== "Resolved"
    );

    const newHandover: Handover = {
      id: `HO-${105 + handovers.length}`,
      projectId: project.id,
      transitionType: input.transitionType,
      departingPersonId: input.departingPersonId,
      incomingPersonId: input.incomingPersonId,
      status: "In Review",
      createdAt: "Just now",
      updatedAt: "Just now",
      reviewerName: "Elena Rostova",
      coverageNote: `Generated from ${project.sources
        .map((s) => `${s.platform} (${s.recordsCount} records)`)
        .join(", ")}. Private DMs excluded by policy.`,
      sections: [
        {
          id: `sec-ctx-${Date.now()}`,
          title: "Project context",
          content: project.description,
          label: "Confirmed",
          sources: [SOURCES_CATALOG.meet_ecom_sync],
        },
        {
          id: `sec-resp-${Date.now()}`,
          title: "Responsibilities being transferred",
          content:
            assignedTasks.length > 0
              ? assignedTasks
                  .map((t) => `• ${t.key}: ${t.title} (${t.status})`)
                  .join("\n")
              : `Supporting responsibilities on ${project.name} for ${departing?.name ?? "team member"}.`,
          label: "Confirmed",
          sources: assignedTasks.flatMap((t) => t.sources).slice(0, 2),
        },
        {
          id: `sec-blk-${Date.now()}`,
          title: "Blockers and risks",
          content:
            activeBlockers.length > 0
              ? activeBlockers
                  .map((b) => `• ${b.title} (${b.impact} impact): ${b.description}`)
                  .join("\n")
              : "No active blockers directly assigned in connected sources.",
          label: activeBlockers.length > 0 ? "Confirmed" : "Inferred",
          sources: activeBlockers.flatMap((b) => b.sources).slice(0, 2),
        },
        {
          id: `sec-act-${Date.now()}`,
          title: "Recommended first actions (Recommendations, not commitments)",
          content:
            "• Review source-linked tasks and confirm any items marked Unverified or Conflicting.\n• Sync with the project owner to confirm access to connected Jira and Slack scopes.",
          label: "Inferred",
          sources: [],
        },
      ],
    };

    setHandovers((prev) => [newHandover, ...prev]);
    appendAudit(
      "Generated handover draft",
      `${newHandover.id} (${departing?.name ?? "Member"} → ${
        incoming?.name ?? "Unassigned"
      })`,
      project.name
    );
    return newHandover;
  };

  const updateHandoverSection = (
    handoverId: string,
    sectionId: string,
    content: string
  ) => {
    setHandovers((prev) =>
      prev.map((h) =>
        h.id === handoverId
          ? {
              ...h,
              updatedAt: "Just now",
              sections: h.sections.map((s) =>
                s.id === sectionId ? { ...s, content } : s
              ),
            }
          : h
      )
    );
  };

  const approveHandover = (handoverId: string) => {
    setHandovers((prev) =>
      prev.map((h) =>
        h.id === handoverId
          ? { ...h, status: "Approved & Shared", updatedAt: "Just now" }
          : h
      )
    );
    appendAudit("Approved & shared handover", handoverId, "Handovers");
  };

  const triggerSync = (projectId: string) => {
    setProjects((prev) =>
      prev.map((p) =>
        p.id === projectId
          ? {
              ...p,
              lastUpdated: "Just now",
              sources: p.sources.map((s) => ({
                ...s,
                status: "Connected",
                lastSync: "Just now",
              })),
            }
          : p
      )
    );
    const proj = projects.find((p) => p.id === projectId);
    appendAudit("Manual source sync", proj?.name ?? projectId, "Integrations");
  };

  return (
    <WorkspaceContext.Provider
      value={{
        organization: "Acme Cloud Corp",
        activeRole,
        setActiveRole,
        projects,
        people,
        handovers,
        reviewItems,
        auditLog,
        activeProjectId,
        setActiveProjectId,
        resolveReviewItem,
        createHandover,
        updateHandoverSection,
        approveHandover,
        triggerSync,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace must be used inside WorkspaceProvider");
  }
  return ctx;
}
