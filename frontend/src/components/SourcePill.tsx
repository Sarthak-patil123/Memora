"use client";

import { useState } from "react";
import { SourcePlatform, SourceReference } from "@/types/contextbridge";
import { ExternalLink, FileText, Hash, Video } from "lucide-react";

const PLATFORM_STYLE: Record<
  SourcePlatform,
  { badge: string; icon: typeof FileText }
> = {
  "Jira Cloud": {
    badge: "bg-blue-50 text-blue-800 border-blue-200",
    icon: FileText,
  },
  Slack: {
    badge: "bg-purple-50 text-purple-800 border-purple-200",
    icon: Hash,
  },
  "Google Meet": {
    badge: "bg-teal-50 text-teal-800 border-teal-200",
    icon: Video,
  },
};

export function SourcePill({ source }: { source: SourceReference }) {
  const [expanded, setExpanded] = useState(false);
  const style = PLATFORM_STYLE[source.platform];
  const Icon = style.icon;

  return (
    <div className="inline-block">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs font-medium transition hover:opacity-85 ${style.badge}`}
        title="Click to inspect source evidence"
      >
        <Icon className="h-3 w-3 shrink-0" />
        <span className="max-w-[200px] truncate">{source.title}</span>
        <ExternalLink className="h-2.5 w-2.5 opacity-60" />
      </button>

      {expanded && (
        <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-1.5">
            <span className="font-semibold text-slate-900">
              {source.platform} · {source.title}
            </span>
            <span className="text-slate-500">
              {source.author} · {source.timestamp}
            </span>
          </div>
          <p className="mt-2 leading-relaxed text-slate-700">
            “{source.excerpt}”
          </p>
        </div>
      )}
    </div>
  );
}
