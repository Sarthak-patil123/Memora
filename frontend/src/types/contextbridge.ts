export type EvidenceLabel =
  | "Confirmed"
  | "Inferred"
  | "Conflicting"
  | "Unverified"
  | "Outdated";

export type SourcePlatform = "Jira Cloud" | "Slack" | "Google Meet";

export type UserRole =
  | "Project Owner"
  | "Org Admin"
  | "Incoming Employee"
  | "Team Member";

export interface SourceReference {
  id: string;
  platform: SourcePlatform;
  title: string;
  excerpt: string;
  author: string;
  timestamp: string;
  url: string;
}

export interface TaskItem {
  id: string;
  key: string;
  title: string;
  status: "Done" | "In Progress" | "Pending" | "Blocked";
  assigneeId: string;
  dueDate: string;
  label: EvidenceLabel;
  summary: string;
  sources: SourceReference[];
}

export interface DecisionItem {
  id: string;
  statement: string;
  date: string;
  status: "Confirmed" | "Proposed" | "Reversed";
  label: EvidenceLabel;
  rationale: string;
  participants: string[];
  sources: SourceReference[];
}

export interface BlockerItem {
  id: string;
  title: string;
  impact: "High" | "Medium" | "Low";
  status: "Unresolved" | "Needs Confirmation" | "Resolved";
  label: EvidenceLabel;
  ownerId: string | null;
  firstObserved: string;
  lastObserved: string;
  description: string;
  relatedTaskKey?: string;
  sources: SourceReference[];
}

export interface DependencyItem {
  id: string;
  upstream: string;
  downstream: string;
  relationship: string;
  ownerId: string;
  label: EvidenceLabel;
  sources: SourceReference[];
}

export interface TimelineEvent {
  id: string;
  timestamp: string;
  platform: SourcePlatform;
  actor: string;
  summary: string;
  category: "Task" | "Decision" | "Blocker" | "Discussion" | "Meeting";
  label: EvidenceLabel;
  sourceRef: SourceReference;
}

export interface ProjectSourceConfig {
  platform: SourcePlatform;
  scopeName: string;
  status: "Connected" | "Sync Delayed" | "Disconnected";
  lastSync: string;
  recordsCount: number;
  permissions: string;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  status: "Healthy" | "Needs attention" | "Transition active";
  lastUpdated: string;
  teamIds: string[];
  tasks: TaskItem[];
  decisions: DecisionItem[];
  blockers: BlockerItem[];
  dependencies: DependencyItem[];
  timeline: TimelineEvent[];
  sources: ProjectSourceConfig[];
}

export interface Person {
  id: string;
  name: string;
  initials: string;
  roleTitle: string;
  projectRole: UserRole;
  avatarColor: string;
  transitionStatus?: "Permanent departure" | "Temporary leave" | "Incoming replacement" | "Active";
  projectIds: string[];
  ambiguousItems: {
    id: string;
    description: string;
    reason: string;
    label: EvidenceLabel;
  }[];
}

export interface HandoverSection {
  id: string;
  title: string;
  content: string;
  label: EvidenceLabel;
  sources: SourceReference[];
}

export interface Handover {
  id: string;
  projectId: string;
  transitionType: "Permanent departure" | "Temporary leave";
  departingPersonId: string;
  incomingPersonId: string | null;
  status: "Draft" | "In Review" | "Approved & Shared";
  createdAt: string;
  updatedAt: string;
  reviewerName: string;
  coverageNote: string;
  sections: HandoverSection[];
}

export interface ReviewItem {
  id: string;
  projectId: string;
  title: string;
  category: "Conflict" | "Unverified Fact" | "Ambiguous Ownership";
  label: EvidenceLabel;
  description: string;
  leftClaim?: {
    source: SourcePlatform;
    statement: string;
    timestamp: string;
    author: string;
  };
  rightClaim?: {
    source: SourcePlatform;
    statement: string;
    timestamp: string;
    author: string;
  };
  status: "Pending Review" | "Confirmed" | "Corrected";
  resolutionNote?: string;
}

export interface AssistantMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  evidenceLabel?: EvidenceLabel;
  citations?: SourceReference[];
  conflictNote?: string;
  recommendedNextStep?: string;
}

export interface AuditEntry {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  target: string;
  scope: string;
}
