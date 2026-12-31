import { EvidenceLabel } from "@/types/contextbridge";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  HelpCircle,
  Sparkles,
} from "lucide-react";

const LABEL_STYLES: Record<
  EvidenceLabel,
  { bg: string; text: string; border: string; icon: typeof CheckCircle2 }
> = {
  Confirmed: {
    bg: "bg-emerald-50",
    text: "text-emerald-800",
    border: "border-emerald-200",
    icon: CheckCircle2,
  },
  Inferred: {
    bg: "bg-sky-50",
    text: "text-sky-800",
    border: "border-sky-200",
    icon: Sparkles,
  },
  Conflicting: {
    bg: "bg-rose-50",
    text: "text-rose-800",
    border: "border-rose-200",
    icon: AlertTriangle,
  },
  Unverified: {
    bg: "bg-amber-50",
    text: "text-amber-800",
    border: "border-amber-200",
    icon: HelpCircle,
  },
  Outdated: {
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-200",
    icon: Clock,
  },
};

export function EvidenceBadge({ label }: { label: EvidenceLabel }) {
  const style = LABEL_STYLES[label];
  const Icon = style.icon;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${style.bg} ${style.text} ${style.border}`}
    >
      <Icon className="h-3 w-3 shrink-0" />
      {label}
    </span>
  );
}
