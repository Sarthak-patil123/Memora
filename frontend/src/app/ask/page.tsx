"use client";

import { useRef, useState } from "react";
import { AlertCircle, Send, Sparkles } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { AssistantMessage } from "@/types/contextbridge";
import { SOURCES_CATALOG } from "@/data/mockData";
import { EvidenceBadge } from "@/components/EvidenceBadge";
import { SourcePill } from "@/components/SourcePill";

const STARTER_QUESTIONS = [
  "What should I work on first?",
  "Why is payment integration blocked?",
  "Was the database migration completed?",
  "Why did we choose PostgreSQL?",
  "What did the previous owner investigate?",
];

export default function AskPage() {
  const { projects, activeProjectId, setActiveProjectId } = useWorkspace();
  const project =
    projects.find((p) => p.id === activeProjectId) ?? projects[0];

  const [input, setInput] = useState("");
  const msgCounterRef = useRef(1);
  const [messages, setMessages] = useState<AssistantMessage[]>([
    {
      id: "msg-welcome",
      role: "assistant",
      timestamp: "Now",
      evidenceLabel: "Confirmed",
      content: `Ask any question about ${project.name}. Every factual claim is grounded in connected Jira, Slack, and Google Meet records—if evidence is missing or conflicting, I will state that explicitly.`,
    },
  ]);

  const buildGroundedReply = (
    query: string,
    replyId: string
  ): AssistantMessage => {
    const q = query.toLowerCase();

    if (project.id !== "e-commerce-platform") {
      return {
        id: replyId,
        role: "assistant",
        timestamp: "Just now",
        evidenceLabel: "Confirmed",
        content: `In ${project.name}, there are ${project.tasks.length} tracked task(s) and ${project.blockers.length} active blocker(s).`,
        citations: project.tasks.flatMap((t) => t.sources).slice(0, 2),
      };
    }

    if (q.includes("work on first") || q.includes("first")) {
      return {
        id: replyId,
        role: "assistant",
        timestamp: "Just now",
        evidenceLabel: "Confirmed",
        content:
          "Confirmed facts: ECOM-210 (Payment webhook signature verification) is currently Blocked on the Gateway team rotating the sandbox signing secret, and ECOM-219 (External tax calculation fallback) is In Progress.",
        recommendedNextStep:
          "Recommendation (not an existing commitment): Follow up in #eng-payments on the Gateway secret rotation ETA, then confirm ECOM-214 status with Samira Chen.",
        citations: [
          SOURCES_CATALOG.jira_ecom_210,
          SOURCES_CATALOG.slack_payments_1,
          SOURCES_CATALOG.jira_ecom_219,
        ],
      };
    }

    if (q.includes("payment") || q.includes("blocked")) {
      return {
        id: replyId,
        role: "assistant",
        timestamp: "Just now",
        evidenceLabel: "Confirmed",
        content:
          "Payment integration (ECOM-210) is blocked because sandbox webhook signature verification fails HMAC checks on retried payloads. Maya Lin verified the local raw-body middleware fix on 23 Dec 2026, and the team is waiting on the Gateway team to rotate the sandbox signing secret.",
        citations: [
          SOURCES_CATALOG.jira_ecom_210,
          SOURCES_CATALOG.slack_payments_1,
        ],
      };
    }

    if (q.includes("migration") || q.includes("database")) {
      return {
        id: replyId,
        role: "assistant",
        timestamp: "Just now",
        evidenceLabel: "Conflicting",
        content:
          "Not confirmed in the available records — sources disagree. Jira ECOM-214 (22 Dec 2026) remains Blocked awaiting DBA signoff, whereas Samira Chen posted in Slack #proj-ecommerce-core (23 Dec 2026) that staging validation passed with zero lock timeouts.",
        conflictNote:
          "Flagged in Review Queue: Jira authoritative status vs Slack informal update.",
        citations: [
          SOURCES_CATALOG.jira_ecom_214,
          SOURCES_CATALOG.slack_migration_fix,
        ],
      };
    }

    if (q.includes("postgresql") || q.includes("postgres")) {
      return {
        id: replyId,
        role: "assistant",
        timestamp: "Just now",
        evidenceLabel: "Confirmed",
        content:
          "PostgreSQL was retained for the transactional order ledger (decision confirmed 19 Dec 2026 by Elena Rostova, Maya Lin, and Arjun Patel) to preserve strict ACID guarantees during concurrent payment retries and partial refund entries.",
        citations: [SOURCES_CATALOG.meet_ecom_sync],
      };
    }

    if (q.includes("previous owner") || q.includes("investigate") || q.includes("maya")) {
      return {
        id: replyId,
        role: "assistant",
        timestamp: "Just now",
        evidenceLabel: "Confirmed",
        content:
          "Maya Lin investigated two main areas recently: (1) Raw-body middleware whitespace stripping in the local proxy for Stripe webhook HMAC verification (23 Dec 2026), and (2) Redis-backed caching for external tax API rate limits (21 Dec 2026).",
        citations: [
          SOURCES_CATALOG.slack_payments_1,
          SOURCES_CATALOG.jira_ecom_219,
        ],
      };
    }

    return {
      id: replyId,
      role: "assistant",
      timestamp: "Just now",
      evidenceLabel: "Unverified",
      content:
        "Not confirmed in the available records. No connected Jira issue, Slack message, or Google Meet transcript in this project establishes a confirmed answer for that query.",
    };
  };

  const handleSend = (text?: string) => {
    const query = (text ?? input).trim();
    if (!query) return;

    const seq = msgCounterRef.current++;
    const userMsg: AssistantMessage = {
      id: `u-${seq}`,
      role: "user",
      content: query,
      timestamp: "Just now",
    };
    const reply = buildGroundedReply(query, `a-${seq}`);
    setMessages((prev) => [...prev, userMsg, reply]);
    if (!text) setInput("");
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200 bg-white p-6 shadow-2xs sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-slate-900">
            Ask ContextBridge
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Evidence-backed project assistant. Answers only from authorized,
            source-linked project knowledge.
          </p>
        </div>
        <select
          value={project.id}
          onChange={(e) => setActiveProjectId(e.target.value)}
          className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-semibold text-slate-800"
          aria-label="Project context"
        >
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              Context: {p.name}
            </option>
          ))}
        </select>
      </div>

      {/* Starter Questions */}
      <div className="flex flex-wrap gap-2">
        {STARTER_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => handleSend(q)}
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-2xs transition hover:border-teal-400 hover:text-teal-800"
          >
            <Sparkles className="h-3 w-3 text-teal-600" />
            {q}
          </button>
        ))}
      </div>

      {/* Chat Transcript */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="max-h-[520px] space-y-4 overflow-y-auto p-5">
          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${
                msg.role === "user" ? "justify-end" : "justify-start"
              }`}
            >
              <div
                className={`max-w-2xl rounded-xl p-4 text-sm ${
                  msg.role === "user"
                    ? "bg-slate-900 text-white"
                    : "border border-slate-200 bg-slate-50 text-slate-800"
                }`}
              >
                {msg.role === "assistant" && msg.evidenceLabel && (
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-500">
                      {project.name} · Assistant
                    </span>
                    <EvidenceBadge label={msg.evidenceLabel} />
                  </div>
                )}

                <p className="leading-relaxed">{msg.content}</p>

                {msg.conflictNote && (
                  <div className="mt-2.5 flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                    <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                    {msg.conflictNote}
                  </div>
                )}

                {msg.recommendedNextStep && (
                  <div className="mt-2.5 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
                    {msg.recommendedNextStep}
                  </div>
                )}

                {msg.citations && msg.citations.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-200 pt-2.5">
                    {msg.citations.map((src) => (
                      <SourcePill key={src.id} source={src} />
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>

        {/* Input */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
          className="flex items-center gap-2 border-t border-slate-200 p-4"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={`Ask a question about ${project.name}...`}
            className="flex-1 rounded-lg border border-slate-200 px-3.5 py-2 text-sm focus:border-teal-600 focus:outline-none"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-sm font-medium text-white hover:bg-teal-800"
          >
            <Send className="h-4 w-4" />
            Ask
          </button>
        </form>
      </div>
    </div>
  );
}
