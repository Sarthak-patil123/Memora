import {
  AuditEntry,
  Handover,
  Person,
  Project,
  ReviewItem,
  SourceReference,
} from "@/types/contextbridge";

export const SOURCES_CATALOG: Record<string, SourceReference> = {
  jira_ecom_210: {
    id: "jira_ecom_210",
    platform: "Jira Cloud",
    title: "ECOM-210: Payment webhook signature verification",
    excerpt:
      "Status: Blocked. Sandbox webhook signature fails HMAC check when Stripe CLI forwards retried payloads.",
    author: "Maya Lin",
    timestamp: "23 Dec 2026, 14:20",
    url: "#source-jira-ecom-210",
  },
  slack_payments_1: {
    id: "slack_payments_1",
    platform: "Slack",
    title: "#eng-payments thread",
    excerpt:
      "Maya: Verified the raw body middleware strips trailing whitespace in local proxy. Waiting on Gateway team secret rotation.",
    author: "Maya Lin",
    timestamp: "23 Dec 2026, 15:45",
    url: "#source-slack-payments-1",
  },
  meet_ecom_sync: {
    id: "meet_ecom_sync",
    platform: "Google Meet",
    title: "E-commerce Weekly Architecture Sync (Transcript)",
    excerpt:
      "Elena: Let's retain PostgreSQL for transactional order ledger so we keep ACID guarantees during payment retries.",
    author: "Elena Rostova",
    timestamp: "19 Dec 2026, 10:30",
    url: "#source-meet-ecom-sync",
  },
  jira_ecom_214: {
    id: "jira_ecom_214",
    platform: "Jira Cloud",
    title: "ECOM-214: Validate v4 order ledger migration",
    excerpt:
      "Status: Blocked — Awaiting DBA signoff on composite index lock duration.",
    author: "Arjun Patel",
    timestamp: "22 Dec 2026, 17:10",
    url: "#source-jira-ecom-214",
  },
  slack_migration_fix: {
    id: "slack_migration_fix",
    platform: "Slack",
    title: "#proj-ecommerce-core",
    excerpt:
      "Samira: Migration validation passed in staging with zero lock timeouts! Should be good to ship.",
    author: "Samira Chen",
    timestamp: "23 Dec 2026, 16:05",
    url: "#source-slack-migration-fix",
  },
  jira_ecom_205: {
    id: "jira_ecom_205",
    platform: "Jira Cloud",
    title: "ECOM-205: Checkout cart currency rounding",
    excerpt: "Status: Done. Tested across USD, EUR, and JPY decimal rules.",
    author: "Maya Lin",
    timestamp: "20 Dec 2026, 11:00",
    url: "#source-jira-ecom-205",
  },
  jira_ecom_219: {
    id: "jira_ecom_219",
    platform: "Jira Cloud",
    title: "ECOM-219: External tax calculation fallback",
    excerpt:
      "Status: In Progress. Vendor contract notes 50 req/s burst cap; caching layer needed before peak load.",
    author: "Maya Lin",
    timestamp: "21 Dec 2026, 09:40",
    url: "#source-jira-ecom-219",
  },
  meet_tax_review: {
    id: "meet_tax_review",
    platform: "Google Meet",
    title: "Checkout Readiness Review (Transcript)",
    excerpt:
      "Arjun: I think the tax vendor bumped us to 100 req/s last month, though we haven't checked the dashboard.",
    author: "Arjun Patel",
    timestamp: "22 Dec 2026, 14:00",
    url: "#source-meet-tax-review",
  },
  jira_portal_102: {
    id: "jira_portal_102",
    platform: "Jira Cloud",
    title: "PORT-102: SSO session refresh banner",
    excerpt: "Status: Done. Deployed to staging and verified with Okta.",
    author: "Samira Chen",
    timestamp: "22 Dec 2026, 13:15",
    url: "#source-jira-portal-102",
  },
  jira_bill_44: {
    id: "jira_bill_44",
    platform: "Jira Cloud",
    title: "BILL-44: Nightly invoice reconciliation job",
    excerpt:
      "Status: Blocked. Waiting for finance sandbox CSV export schedule update.",
    author: "Arjun Patel",
    timestamp: "21 Dec 2026, 16:30",
    url: "#source-jira-bill-44",
  },
};

export const INITIAL_PEOPLE: Person[] = [
  {
    id: "maya",
    name: "Maya Lin",
    initials: "ML",
    roleTitle: "Staff Backend Engineer",
    projectRole: "Team Member",
    avatarColor: "bg-teal-700 text-white",
    transitionStatus: "Permanent departure",
    projectIds: ["e-commerce-platform"],
    ambiguousItems: [
      {
        id: "amb-1",
        description: "Tax API rate-limit follow-up with vendor",
        reason:
          "Mentioned in #proj-ecommerce-core by Maya, but Jira ECOM-219 is unassigned for vendor outreach.",
        label: "Inferred",
      },
    ],
  },
  {
    id: "david",
    name: "David Kim",
    initials: "DK",
    roleTitle: "Senior Backend Engineer",
    projectRole: "Incoming Employee",
    avatarColor: "bg-sky-700 text-white",
    transitionStatus: "Incoming replacement",
    projectIds: ["e-commerce-platform", "billing-reconciliation"],
    ambiguousItems: [],
  },
  {
    id: "elena",
    name: "Elena Rostova",
    initials: "ER",
    roleTitle: "Engineering Manager",
    projectRole: "Project Owner",
    avatarColor: "bg-slate-800 text-white",
    transitionStatus: "Active",
    projectIds: [
      "e-commerce-platform",
      "customer-portal-v2",
      "billing-reconciliation",
    ],
    ambiguousItems: [],
  },
  {
    id: "arjun",
    name: "Arjun Patel",
    initials: "AP",
    roleTitle: "Data & Platform Engineer",
    projectRole: "Team Member",
    avatarColor: "bg-indigo-700 text-white",
    transitionStatus: "Temporary leave",
    projectIds: ["e-commerce-platform", "billing-reconciliation"],
    ambiguousItems: [
      {
        id: "amb-2",
        description: "DBA signoff escalation for order ledger",
        reason:
          "Arjun opened ECOM-214, but Slack notes Elena may handle DBA signoff while Arjun is on leave.",
        label: "Unverified",
      },
    ],
  },
  {
    id: "samira",
    name: "Samira Chen",
    initials: "SC",
    roleTitle: "Frontend Lead",
    projectRole: "Team Member",
    avatarColor: "bg-emerald-700 text-white",
    transitionStatus: "Active",
    projectIds: ["e-commerce-platform", "customer-portal-v2"],
    ambiguousItems: [],
  },
];

export const INITIAL_PROJECTS: Project[] = [
  {
    id: "e-commerce-platform",
    name: "E-commerce Platform",
    description:
      "Core checkout, payment gateway integration, order ledger, and tax calculation services.",
    status: "Needs attention",
    lastUpdated: "18 minutes ago",
    teamIds: ["elena", "maya", "arjun", "samira", "david"],
    tasks: [
      {
        id: "t-1",
        key: "ECOM-210",
        title: "Payment webhook signature verification",
        status: "Blocked",
        assigneeId: "maya",
        dueDate: "28 Dec 2026",
        label: "Confirmed",
        summary:
          "Blocked on Gateway team rotating the sandbox webhook signing secret after proxy middleware fix.",
        sources: [
          SOURCES_CATALOG.jira_ecom_210,
          SOURCES_CATALOG.slack_payments_1,
        ],
      },
      {
        id: "t-2",
        key: "ECOM-214",
        title: "Validate v4 order ledger migration",
        status: "Blocked",
        assigneeId: "arjun",
        dueDate: "27 Dec 2026",
        label: "Conflicting",
        summary:
          "Jira shows Blocked awaiting DBA signoff, while Slack #proj-ecommerce-core reports staging validation passed.",
        sources: [
          SOURCES_CATALOG.jira_ecom_214,
          SOURCES_CATALOG.slack_migration_fix,
        ],
      },
      {
        id: "t-3",
        key: "ECOM-219",
        title: "External tax calculation fallback",
        status: "In Progress",
        assigneeId: "maya",
        dueDate: "30 Dec 2026",
        label: "Unverified",
        summary:
          "Implementing Redis-backed rate limit fallback; exact vendor burst quota (50 vs 100 req/s) needs confirmation.",
        sources: [
          SOURCES_CATALOG.jira_ecom_219,
          SOURCES_CATALOG.meet_tax_review,
        ],
      },
      {
        id: "t-4",
        key: "ECOM-205",
        title: "Checkout cart currency rounding",
        status: "Done",
        assigneeId: "maya",
        dueDate: "20 Dec 2026",
        label: "Confirmed",
        summary:
          "Completed and verified across USD, EUR, and JPY rounding edge cases.",
        sources: [SOURCES_CATALOG.jira_ecom_205],
      },
      {
        id: "t-5",
        key: "ECOM-222",
        title: "Order confirmation email localization",
        status: "Pending",
        assigneeId: "samira",
        dueDate: "04 Jan 2027",
        label: "Confirmed",
        summary: "Queued behind checkout currency rounding release.",
        sources: [SOURCES_CATALOG.jira_ecom_205],
      },
    ],
    decisions: [
      {
        id: "dec-1",
        statement: "Retain PostgreSQL for transactional order ledger data",
        date: "19 Dec 2026",
        status: "Confirmed",
        label: "Confirmed",
        rationale:
          "Strict ACID guarantees needed during concurrent payment retries and partial refund ledger entries.",
        participants: ["Elena Rostova", "Maya Lin", "Arjun Patel"],
        sources: [SOURCES_CATALOG.meet_ecom_sync],
      },
      {
        id: "dec-2",
        statement: "Use Stripe PaymentIntents API for all new checkout flows",
        date: "14 Dec 2026",
        status: "Confirmed",
        label: "Confirmed",
        rationale:
          "Supports 3DS2 authentication and idempotent webhook retries out of the box.",
        participants: ["Maya Lin", "Samira Chen"],
        sources: [SOURCES_CATALOG.slack_payments_1],
      },
      {
        id: "dec-3",
        statement: "Defer multi-currency merchant settlement to Q2 2027",
        date: "22 Dec 2026",
        status: "Proposed",
        label: "Inferred",
        rationale:
          "Inferred from sprint scope reduction in Checkout Readiness Review; no formal signoff ticket yet.",
        participants: ["Elena Rostova", "Samira Chen"],
        sources: [SOURCES_CATALOG.meet_tax_review],
      },
    ],
    blockers: [
      {
        id: "blk-1",
        title: "Payment integration — unresolved",
        impact: "High",
        status: "Unresolved",
        label: "Confirmed",
        ownerId: "maya",
        firstObserved: "21 Dec 2026",
        lastObserved: "23 Dec 2026",
        description:
          "Sandbox webhook signature verification fails on retried payloads; waiting on Gateway team secret rotation.",
        relatedTaskKey: "ECOM-210",
        sources: [
          SOURCES_CATALOG.jira_ecom_210,
          SOURCES_CATALOG.slack_payments_1,
        ],
      },
      {
        id: "blk-2",
        title: "Migration validation — needs confirmation",
        impact: "High",
        status: "Needs Confirmation",
        label: "Conflicting",
        ownerId: "arjun",
        firstObserved: "22 Dec 2026",
        lastObserved: "23 Dec 2026",
        description:
          "Jira ECOM-214 remains Blocked for DBA signoff, while Samira reported staging validation passed in Slack.",
        relatedTaskKey: "ECOM-214",
        sources: [
          SOURCES_CATALOG.jira_ecom_214,
          SOURCES_CATALOG.slack_migration_fix,
        ],
      },
      {
        id: "blk-3",
        title: "Tax API burst quota discrepancy",
        impact: "Medium",
        status: "Needs Confirmation",
        label: "Unverified",
        ownerId: "maya",
        firstObserved: "21 Dec 2026",
        lastObserved: "22 Dec 2026",
        description:
          "Jira cites 50 req/s limit while meeting transcript mentions an unverified bump to 100 req/s.",
        relatedTaskKey: "ECOM-219",
        sources: [
          SOURCES_CATALOG.jira_ecom_219,
          SOURCES_CATALOG.meet_tax_review,
        ],
      },
    ],
    dependencies: [
      {
        id: "dep-1",
        upstream: "Gateway Team Secret Rotation",
        downstream: "ECOM-210 Payment Webhook Verification",
        relationship: "Blocks end-to-end checkout integration tests",
        ownerId: "maya",
        label: "Confirmed",
        sources: [SOURCES_CATALOG.slack_payments_1],
      },
      {
        id: "dep-2",
        upstream: "ECOM-214 Order Ledger Migration",
        downstream: "ECOM-222 Order Confirmation Localization",
        relationship: "Schema v4 columns required for localized receipt fields",
        ownerId: "arjun",
        label: "Inferred",
        sources: [SOURCES_CATALOG.jira_ecom_214],
      },
    ],
    timeline: [
      {
        id: "tl-1",
        timestamp: "23 Dec 2026, 16:05",
        platform: "Slack",
        actor: "Samira Chen",
        summary:
          "Reported that order ledger migration validation passed in staging with zero lock timeouts.",
        category: "Discussion",
        label: "Conflicting",
        sourceRef: SOURCES_CATALOG.slack_migration_fix,
      },
      {
        id: "tl-2",
        timestamp: "23 Dec 2026, 15:45",
        platform: "Slack",
        actor: "Maya Lin",
        summary:
          "Confirmed raw body middleware fix locally; noted dependency on Gateway team secret rotation.",
        category: "Blocker",
        label: "Confirmed",
        sourceRef: SOURCES_CATALOG.slack_payments_1,
      },
      {
        id: "tl-3",
        timestamp: "23 Dec 2026, 14:20",
        platform: "Jira Cloud",
        actor: "Maya Lin",
        summary:
          "Updated ECOM-210 status to Blocked due to HMAC verification failure on retried webhooks.",
        category: "Task",
        label: "Confirmed",
        sourceRef: SOURCES_CATALOG.jira_ecom_210,
      },
      {
        id: "tl-4",
        timestamp: "22 Dec 2026, 17:10",
        platform: "Jira Cloud",
        actor: "Arjun Patel",
        summary:
          "Marked ECOM-214 Blocked pending DBA signoff on composite index lock duration.",
        category: "Task",
        label: "Confirmed",
        sourceRef: SOURCES_CATALOG.jira_ecom_214,
      },
      {
        id: "tl-5",
        timestamp: "19 Dec 2026, 10:30",
        platform: "Google Meet",
        actor: "Elena Rostova",
        summary:
          "Confirmed decision to retain PostgreSQL for transactional order ledger data.",
        category: "Decision",
        label: "Confirmed",
        sourceRef: SOURCES_CATALOG.meet_ecom_sync,
      },
    ],
    sources: [
      {
        platform: "Jira Cloud",
        scopeName: "Project ECOM (Read-only)",
        status: "Connected",
        lastSync: "18 minutes ago",
        recordsCount: 48,
        permissions: "read:jira-work, webhook:issue_updated",
      },
      {
        platform: "Slack",
        scopeName: "#proj-ecommerce-core, #eng-payments",
        status: "Connected",
        lastSync: "18 minutes ago",
        recordsCount: 164,
        permissions: "channels:history, channels:read (DMs excluded)",
      },
      {
        platform: "Google Meet",
        scopeName: "E-commerce Weekly Sync & Readiness Review",
        status: "Connected",
        lastSync: "1 hour ago",
        recordsCount: 9,
        permissions: "meetings.space.readonly, transcripts.readonly",
      },
    ],
  },
  {
    id: "customer-portal-v2",
    name: "Customer Portal v2",
    description:
      "Self-service customer dashboard, SSO session management, and billing history view.",
    status: "Healthy",
    lastUpdated: "42 minutes ago",
    teamIds: ["elena", "samira"],
    tasks: [
      {
        id: "t-p1",
        key: "PORT-102",
        title: "SSO session refresh banner",
        status: "Done",
        assigneeId: "samira",
        dueDate: "22 Dec 2026",
        label: "Confirmed",
        summary: "Deployed to staging and verified with Okta.",
        sources: [SOURCES_CATALOG.jira_portal_102],
      },
    ],
    decisions: [
      {
        id: "dec-p1",
        statement: "Use PKCE flow for all customer portal SPA logins",
        date: "12 Dec 2026",
        status: "Confirmed",
        label: "Confirmed",
        rationale: "Eliminates client secret exposure in browser bundle.",
        participants: ["Elena Rostova", "Samira Chen"],
        sources: [SOURCES_CATALOG.jira_portal_102],
      },
    ],
    blockers: [],
    dependencies: [],
    timeline: [
      {
        id: "tl-p1",
        timestamp: "22 Dec 2026, 13:15",
        platform: "Jira Cloud",
        actor: "Samira Chen",
        summary: "Completed PORT-102 SSO session refresh banner.",
        category: "Task",
        label: "Confirmed",
        sourceRef: SOURCES_CATALOG.jira_portal_102,
      },
    ],
    sources: [
      {
        platform: "Jira Cloud",
        scopeName: "Project PORT (Read-only)",
        status: "Connected",
        lastSync: "42 minutes ago",
        recordsCount: 27,
        permissions: "read:jira-work",
      },
      {
        platform: "Slack",
        scopeName: "#proj-customer-portal",
        status: "Connected",
        lastSync: "42 minutes ago",
        recordsCount: 73,
        permissions: "channels:history",
      },
      {
        platform: "Google Meet",
        scopeName: "Portal Design Sync",
        status: "Connected",
        lastSync: "3 hours ago",
        recordsCount: 4,
        permissions: "meetings.space.readonly",
      },
    ],
  },
  {
    id: "billing-reconciliation",
    name: "Billing Reconciliation Engine",
    description:
      "Automated nightly ledger reconciliation between Stripe payouts and internal invoices.",
    status: "Transition active",
    lastUpdated: "2 hours ago",
    teamIds: ["elena", "arjun", "david"],
    tasks: [
      {
        id: "t-b1",
        key: "BILL-44",
        title: "Nightly invoice reconciliation job",
        status: "Blocked",
        assigneeId: "arjun",
        dueDate: "29 Dec 2026",
        label: "Confirmed",
        summary: "Waiting for finance sandbox CSV export schedule update.",
        sources: [SOURCES_CATALOG.jira_bill_44],
      },
    ],
    decisions: [],
    blockers: [
      {
        id: "blk-b1",
        title: "Finance sandbox CSV schedule mismatch",
        impact: "Medium",
        status: "Unresolved",
        label: "Confirmed",
        ownerId: "arjun",
        firstObserved: "21 Dec 2026",
        lastObserved: "21 Dec 2026",
        description:
          "Export runs at 03:00 UTC instead of 01:00 UTC, causing reconciliation job to miss daily batch.",
        relatedTaskKey: "BILL-44",
        sources: [SOURCES_CATALOG.jira_bill_44],
      },
    ],
    dependencies: [],
    timeline: [
      {
        id: "tl-b1",
        timestamp: "21 Dec 2026, 16:30",
        platform: "Jira Cloud",
        actor: "Arjun Patel",
        summary: "Flagged BILL-44 as Blocked due to finance CSV export timing.",
        category: "Blocker",
        label: "Confirmed",
        sourceRef: SOURCES_CATALOG.jira_bill_44,
      },
    ],
    sources: [
      {
        platform: "Jira Cloud",
        scopeName: "Project BILL (Read-only)",
        status: "Connected",
        lastSync: "2 hours ago",
        recordsCount: 19,
        permissions: "read:jira-work",
      },
      {
        platform: "Slack",
        scopeName: "#ops-billing-reconcile",
        status: "Sync Delayed",
        lastSync: "26 hours ago",
        recordsCount: 51,
        permissions: "channels:history",
      },
    ],
  },
];

export const INITIAL_HANDOVERS: Handover[] = [
  {
    id: "HO-104",
    projectId: "e-commerce-platform",
    transitionType: "Permanent departure",
    departingPersonId: "maya",
    incomingPersonId: "david",
    status: "In Review",
    createdAt: "23 Dec 2026, 16:30",
    updatedAt: "23 Dec 2026, 17:10",
    reviewerName: "Elena Rostova",
    coverageNote:
      "Generated from Jira project ECOM (48 records), Slack #proj-ecommerce-core & #eng-payments (164 messages), and 9 Google Meet transcripts. Private DMs excluded by policy.",
    sections: [
      {
        id: "sec-context",
        title: "Project context",
        content:
          "E-commerce Platform owns the core checkout flow, Stripe PaymentIntents integration, PostgreSQL order ledger, and tax calculation fallback. Currently in pre-launch stabilization ahead of January release.",
        label: "Confirmed",
        sources: [SOURCES_CATALOG.meet_ecom_sync],
      },
      {
        id: "sec-resp",
        title: "Responsibilities being transferred",
        content:
          "1. Payment webhook HMAC verification & Gateway team coordination (ECOM-210).\n2. External tax calculation fallback & Redis caching layer (ECOM-219).\n3. Maintenance of currency rounding rules (ECOM-205, recently completed).",
        label: "Confirmed",
        sources: [SOURCES_CATALOG.jira_ecom_210, SOURCES_CATALOG.jira_ecom_219],
      },
      {
        id: "sec-pending",
        title: "Pending and in-progress work",
        content:
          "ECOM-219 (Tax calculation fallback) is In Progress — caching middleware is written, awaiting confirmation on vendor burst quota before load testing.",
        label: "Unverified",
        sources: [SOURCES_CATALOG.jira_ecom_219],
      },
      {
        id: "sec-blockers",
        title: "Blockers and risks",
        content:
          "High-impact blocker on ECOM-210: Sandbox webhook signature verification fails on retried payloads. Raw body middleware was fixed locally, but Gateway team must rotate the sandbox signing secret.",
        label: "Confirmed",
        sources: [
          SOURCES_CATALOG.jira_ecom_210,
          SOURCES_CATALOG.slack_payments_1,
        ],
      },
      {
        id: "sec-decisions",
        title: "Decisions and rationale",
        content:
          "PostgreSQL is retained for the transactional order ledger to preserve ACID guarantees during payment retries (confirmed 19 Dec 2026 by Elena, Maya, and Arjun). Stripe PaymentIntents API is standardized for all new checkout flows.",
        label: "Confirmed",
        sources: [
          SOURCES_CATALOG.meet_ecom_sync,
          SOURCES_CATALOG.slack_payments_1,
        ],
      },
      {
        id: "sec-deps",
        title: "Dependencies and contacts",
        content:
          "Upstream dependency on Gateway Team for secret rotation (contact: #eng-payments). Downstream dependency: Order Confirmation Localization (ECOM-222, owned by Samira Chen) depends on Order Ledger Migration (ECOM-214).",
        label: "Inferred",
        sources: [
          SOURCES_CATALOG.slack_payments_1,
          SOURCES_CATALOG.jira_ecom_214,
        ],
      },
      {
        id: "sec-questions",
        title: "Open questions",
        content:
          "1. Has ECOM-214 DBA signoff been granted, or was staging validation sufficient? (Conflicting Slack vs Jira state).\n2. Is the external tax API burst quota 50 req/s (Jira) or 100 req/s (Meet transcript)?",
        label: "Conflicting",
        sources: [
          SOURCES_CATALOG.jira_ecom_214,
          SOURCES_CATALOG.slack_migration_fix,
        ],
      },
      {
        id: "sec-actions",
        title: "Recommended first actions (Recommendations, not commitments)",
        content:
          "• Follow up in #eng-payments with Gateway team to confirm sandbox secret rotation ETA.\n• Check with Samira Chen and DBA on ECOM-214 status before merging migration v4.\n• Verify tax vendor dashboard quota before deploying ECOM-219.",
        label: "Inferred",
        sources: [SOURCES_CATALOG.slack_payments_1],
      },
    ],
  },
  {
    id: "HO-103",
    projectId: "billing-reconciliation",
    transitionType: "Temporary leave",
    departingPersonId: "arjun",
    incomingPersonId: "david",
    status: "Approved & Shared",
    createdAt: "21 Dec 2026, 17:00",
    updatedAt: "22 Dec 2026, 09:30",
    reviewerName: "Elena Rostova",
    coverageNote:
      "Generated from Jira project BILL (19 records) and Slack #ops-billing-reconcile (51 messages). Note: Slack sync is 26h delayed.",
    sections: [
      {
        id: "sec-b-context",
        title: "Project context",
        content:
          "Temporary 2-week leave coverage for Billing Reconciliation Engine nightly batch jobs.",
        label: "Confirmed",
        sources: [SOURCES_CATALOG.jira_bill_44],
      },
      {
        id: "sec-b-resp",
        title: "Responsibilities being transferred",
        content:
          "Monitor BILL-44 nightly invoice reconciliation job and coordinate with Finance Ops on CSV export schedule.",
        label: "Confirmed",
        sources: [SOURCES_CATALOG.jira_bill_44],
      },
    ],
  },
];

export const INITIAL_REVIEW_ITEMS: ReviewItem[] = [
  {
    id: "rev-1",
    projectId: "e-commerce-platform",
    title: "ECOM-214 Order ledger migration status conflict",
    category: "Conflict",
    label: "Conflicting",
    description:
      "Authoritative Jira issue remains Blocked, while a Slack message reports staging validation passed.",
    leftClaim: {
      source: "Jira Cloud",
      statement:
        "ECOM-214 is Blocked: Awaiting DBA signoff on composite index lock duration.",
      timestamp: "22 Dec 2026, 17:10",
      author: "Arjun Patel",
    },
    rightClaim: {
      source: "Slack",
      statement:
        "Migration validation passed in staging with zero lock timeouts! Should be good to ship.",
      timestamp: "23 Dec 2026, 16:05",
      author: "Samira Chen",
    },
    status: "Pending Review",
  },
  {
    id: "rev-2",
    projectId: "e-commerce-platform",
    title: "External tax API burst quota (50 req/s vs 100 req/s)",
    category: "Unverified Fact",
    label: "Unverified",
    description:
      "Meeting transcript mentions an unverified quota increase to 100 req/s, contradicting Jira ECOM-219.",
    leftClaim: {
      source: "Jira Cloud",
      statement: "Vendor contract notes 50 req/s burst cap.",
      timestamp: "21 Dec 2026, 09:40",
      author: "Maya Lin",
    },
    rightClaim: {
      source: "Google Meet",
      statement:
        "I think the tax vendor bumped us to 100 req/s last month, though we haven't checked.",
      timestamp: "22 Dec 2026, 14:00",
      author: "Arjun Patel",
    },
    status: "Pending Review",
  },
  {
    id: "rev-3",
    projectId: "e-commerce-platform",
    title: "Ambiguous ownership: Tax API vendor outreach",
    category: "Ambiguous Ownership",
    label: "Inferred",
    description:
      "Maya mentioned following up with the tax vendor in Slack, but no formal assignee is set for vendor escalation.",
    status: "Pending Review",
  },
];

export const INITIAL_AUDIT_LOG: AuditEntry[] = [
  {
    id: "aud-1",
    timestamp: "23 Dec 2026, 17:10",
    actor: "Elena Rostova",
    action: "Opened handover review",
    target: "HO-104 (Maya Lin → David Kim)",
    scope: "E-commerce Platform",
  },
  {
    id: "aud-2",
    timestamp: "23 Dec 2026, 16:30",
    actor: "Elena Rostova",
    action: "Generated handover draft",
    target: "HO-104",
    scope: "E-commerce Platform",
  },
  {
    id: "aud-3",
    timestamp: "22 Dec 2026, 09:30",
    actor: "Elena Rostova",
    action: "Approved & shared handover",
    target: "HO-103 (Arjun Patel → David Kim)",
    scope: "Billing Reconciliation Engine",
  },
  {
    id: "aud-4",
    timestamp: "19 Dec 2026, 11:00",
    actor: "Marcus Vance (Org Admin)",
    action: "Authorized read-only Slack channels",
    target: "#proj-ecommerce-core, #eng-payments",
    scope: "Organization",
  },
];
