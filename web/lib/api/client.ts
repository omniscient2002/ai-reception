import type {
  AnalyticsData,
  Appointment,
  BillingData,
  Call,
  CallStatus,
  Conversation,
  Customer,
  Integration,
  KnowledgeSource,
  LiveCall,
  LiveCallDetail,
  OverviewData,
  PhoneNumber,
  ReceptionistConfig,
  SettingsData,
  TeamMember,
  TestResult,
  UnansweredQuestion,
} from "@/lib/types";
import { calls, liveCalls, overview } from "./mock";
import { customers } from "./mock-customers";
import { appointments } from "./mock-appointments";
import { conversations } from "./mock-inbox";
import { knowledgeSources, unansweredQuestions } from "./mock-knowledge";
import { receptionistConfig } from "./mock-receptionist";
import { analytics } from "./mock-analytics";
import {
  billing,
  integrations,
  liveCallDetails,
  phoneNumbers,
  settings,
  team,
} from "./mock-workspace";

const LATENCY = 220;

function simulateLatency(ms?: number) {
  const d = ms ?? LATENCY + Math.random() * 180;
  return new Promise((r) => setTimeout(r, d));
}

export interface CallFilter {
  status?: CallStatus | "all";
  query?: string;
  intent?: string;
  sentiment?: string;
}

export interface CallsPage {
  items: Call[];
  total: number;
}

export const api = {
  async getOverview(): Promise<OverviewData> {
    await simulateLatency(300);
    return overview;
  },

  async getCalls(filter: CallFilter = {}): Promise<CallsPage> {
    await simulateLatency();
    let items = [...calls];
    if (filter.status && filter.status !== "all") {
      items = items.filter((c) => c.status === filter.status);
    }
    if (filter.intent) {
      items = items.filter((c) => c.intent === filter.intent);
    }
    if (filter.sentiment) {
      items = items.filter((c) => c.sentiment === filter.sentiment);
    }
    if (filter.query) {
      const q = filter.query.toLowerCase();
      items = items.filter(
        (c) =>
          c.callerName.toLowerCase().includes(q) ||
          c.callerPhone.toLowerCase().includes(q) ||
          c.intent.toLowerCase().includes(q),
      );
    }
    items.sort((a, b) => (b.startedAt ?? "").localeCompare(a.startedAt ?? ""));
    return { items, total: items.length };
  },

  async getCall(id: string): Promise<Call | undefined> {
    await simulateLatency(160);
    return calls.find((c) => c.id === id);
  },

  async getLiveCalls(): Promise<LiveCall[]> {
    await simulateLatency(120);
    return liveCalls;
  },

  async getCustomers(): Promise<Customer[]> {
    await simulateLatency();
    return customers;
  },

  async getCustomer(id: string): Promise<Customer | undefined> {
    await simulateLatency(120);
    return customers.find((c) => c.id === id);
  },

  async getAppointments(): Promise<Appointment[]> {
    await simulateLatency();
    return appointments;
  },

  async getConversations(): Promise<Conversation[]> {
    await simulateLatency();
    return conversations;
  },

  async getConversation(id: string): Promise<Conversation | undefined> {
    await simulateLatency(120);
    return conversations.find((c) => c.id === id);
  },

  async getKnowledgeSources(): Promise<KnowledgeSource[]> {
    await simulateLatency();
    return knowledgeSources;
  },

  async getUnansweredQuestions(): Promise<UnansweredQuestion[]> {
    await simulateLatency();
    return unansweredQuestions;
  },

  async getReceptionistConfig(): Promise<ReceptionistConfig> {
    await simulateLatency(200);
    return receptionistConfig;
  },

  async getAnalytics(): Promise<AnalyticsData> {
    await simulateLatency(300);
    return analytics;
  },

  async getIntegrations(): Promise<Integration[]> {
    await simulateLatency();
    return integrations;
  },

  async getPhoneNumbers(): Promise<PhoneNumber[]> {
    await simulateLatency();
    return phoneNumbers;
  },

  async getTeam(): Promise<TeamMember[]> {
    await simulateLatency();
    return team;
  },

  async getBilling(): Promise<BillingData> {
    await simulateLatency();
    return billing;
  },

  async getSettings(): Promise<SettingsData> {
    await simulateLatency();
    return settings;
  },

  async getLiveCallDetails(): Promise<LiveCallDetail[]> {
    await simulateLatency(140);
    return liveCallDetails;
  },

  async runTest(scenarioId: string): Promise<TestResult> {
    await simulateLatency(900);
    const base = scenarioId.startsWith("book") || scenarioId.startsWith("reschedule");
    return {
      score: base ? 94 : 88,
      summary: base
        ? "The receptionist recognised the intent, checked availability and completed the booking correctly."
        : "The receptionist handled the conversation well but missed one policy detail.",
      checks: [
        { label: "Intent recognized", passed: true },
        { label: "Correct answer", passed: true },
        { label: "Calendar action completed", passed: base },
        { label: "Transfer logic correct", passed: true },
      ],
      issues: base
        ? [{ title: "Cancellation policy not mentioned", detail: "The receptionist did not mention the 24-hour cancellation policy when confirming." }]
        : [
            { title: "Pricing partially answered", detail: "The receptionist gave the consultation price but not the full treatment estimate." },
            { title: "Follow-up not offered", detail: "No follow-up was offered for the unanswered portion." },
          ],
      transcript: [
        { id: "t1", speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. How can I help you today?", startMs: 0, endMs: 2600 },
        { id: "t2", speaker: "caller", text: "Hi, I'd like to book an appointment.", startMs: 2800, endMs: 5400 },
        { id: "t3", speaker: "ai", text: "Of course. May I have your name, please?", startMs: 5600, endMs: 7600 },
        { id: "t4", speaker: "caller", text: "It's John.", startMs: 7800, endMs: 9200 },
        { id: "t5", speaker: "ai", text: "Thanks John. I've found a slot tomorrow at 11:00 AM. Shall I book it for you?", startMs: 9400, endMs: 12800 },
        { id: "t6", speaker: "caller", text: "Yes please.", startMs: 13000, endMs: 14400 },
        { id: "t7", speaker: "ai", text: "Your appointment is confirmed. I'll send a confirmation by SMS.", startMs: 14600, endMs: 17600 },
      ],
    };
  },
};

export type Api = typeof api;

export { realApi } from "./real";
export type { RealApi } from "./real";
