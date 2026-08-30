import type { KnowledgeSource, UnansweredQuestion } from "@/lib/types";
import { hoursAgo, daysAgo } from "./datetime";

export const knowledgeSources: KnowledgeSource[] = [
  {
    id: "ks-001",
    name: "smilecare.in",
    type: "website",
    url: "https://smilecare.in",
    status: "synced",
    lastSynced: "14 minutes ago",
    indexedItems: 248,
  },
  {
    id: "ks-002",
    name: "Services & pricing PDF",
    type: "pdf",
    status: "synced",
    lastSynced: "2 hours ago",
    indexedItems: 32,
  },
  {
    id: "ks-003",
    name: "Frequently asked questions",
    type: "faq",
    status: "synced",
    lastSynced: "1 day ago",
    indexedItems: 54,
  },
  {
    id: "ks-004",
    name: "Business hours & policies",
    type: "manual",
    status: "synced",
    lastSynced: "3 days ago",
    indexedItems: 12,
  },
  {
    id: "ks-005",
    name: "Treatment guide",
    type: "url",
    url: "https://smilecare.in/treatments",
    status: "syncing",
    lastSynced: "in progress",
    indexedItems: 0,
  },
  {
    id: "ks-006",
    name: "Insurance providers list",
    type: "drive",
    status: "error",
    lastSynced: "2 days ago",
    indexedItems: 0,
    errors: 3,
  },
];

export const unansweredQuestions: UnansweredQuestion[] = [
  {
    id: "uq-001",
    question: "Do you offer Saturday appointments?",
    affectedCalls: 12,
    at: hoursAgo(3),
  },
  {
    id: "uq-002",
    question: "Do you accept insurance from Star Health?",
    affectedCalls: 7,
    at: hoursAgo(8),
  },
  {
    id: "uq-003",
    question: "Is there parking available at the clinic?",
    affectedCalls: 5,
    at: daysAgo(1),
  },
  {
    id: "uq-004",
    question: "Can I pay in instalments for a root canal?",
    affectedCalls: 4,
    at: daysAgo(2),
  },
];
