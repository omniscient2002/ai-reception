export type CallStatus =
  | "live"
  | "completed"
  | "missed"
  | "failed"
  | "transferred"
  | "voicemail";

export type Sentiment = "positive" | "neutral" | "negative";

export type CallIntent =
  | "Appointment booking"
  | "Reschedule"
  | "Cancellation"
  | "Pricing question"
  | "General question"
  | "Lead capture"
  | "Transfer request"
  | "After-hours";
export type TranscriptSpeaker = "ai" | "caller";

export interface TranscriptSegment {
  id: string;
  speaker: TranscriptSpeaker;
  text: string;
  /** millisecond offset from call start */
  startMs: number;
  endMs: number;
}

export type CallEventType =
  | "call_started"
  | "intent_detected"
  | "calendar_searched"
  | "appointment_booked"
  | "confirmation_sent"
  | "call_completed"
  | "customer_created"
  | "sms_sent"
  | "transferred"
  | "message_taken";

export interface CallEvent {
  id: string;
  type: CallEventType;
  at: string;
  label: string;
  detail?: string;
}

export type ToolStatus = "success" | "failed" | "pending";

export interface CallAction {
  id: string;
  type: string;
  label: string;
  status: ToolStatus;
  detail?: string;
  meta?: Record<string, string>;
}

export interface BusinessOutcome {
  intent: string;
  customer: string;
  result: string;
  revenueOpportunity?: string;
  nextAction?: string;
}

export interface Call {
  id: string;
  callerName: string;
  callerPhone: string;
  direction: "inbound" | "outbound";
  status: CallStatus;
  intent: string;
  sentiment: Sentiment;
  leadQuality?: "high" | "medium" | "low";
  durationSec: number;
  startedAt?: string;
  summary: string;
  outcomeLabel?: string;
  businessOutcome?: BusinessOutcome;
  transcript: TranscriptSegment[];
  events: CallEvent[];
  actions: CallAction[];
  tags: string[];
  needsAttention?: boolean;
  waveform: number[];
  customer?: {
    id: string;
    name: string;
    isNew: boolean;
    phone: string;
    email?: string;
    calls: number;
    appointments: number;
    value: string;
  };
}

export interface LiveCall {
  id: string;
  callerName: string;
  intent: string;
  sentiment: Sentiment;
  elapsedSec: number;
  status: "ai_speaking" | "ai_listening" | "ai_processing";
}

export interface Kpi {
  id: string;
  label: string;
  value: string;
  delta: number;
  deltaLabel: string;
  positiveIsGood: boolean;
}

export interface ActivityPoint {
  time: string;
  label: string;
  calls: number;
  answered: number;
  appointments: number;
}

export interface Accomplishment {
  id: string;
  label: string;
  count: number;
  href: string;
  tone: "success" | "neutral";
}

export interface AttentionItem {
  id: string;
  severity: "warning" | "error" | "info";
  title: string;
  description: string;
  quote?: string;
  timestamp: string;
  actions: { label: string; kind: "primary" | "secondary" }[];
}

export interface OverviewData {
  greeting: string;
  callsToday: number;
  receptionistStatus: "live" | "paused" | "attention" | "offline";
  kpis: Kpi[];
  activity: ActivityPoint[];
  accomplishments: Accomplishment[];
  attention: AttentionItem[];
  liveCalls: LiveCall[];
}

export type ReceptionistStatus = "live" | "paused" | "attention" | "offline";

export type CustomerStatus = "active" | "lead" | "inactive";

export interface CustomerActivity {
  id: string;
  type: "call" | "appointment" | "note" | "follow_up" | "tag";
  label: string;
  at: string;
  detail?: string;
}

export interface Customer {
  id: string;
  name: string;
  phone: string;
  email?: string;
  isNew: boolean;
  status: CustomerStatus;
  calls: number;
  appointments: number;
  value: string;
  lastContact: string;
  createdAt: string;
  tags: string[];
  notes: string;
  followUps: string[];
  activity: CustomerActivity[];
}

export type AppointmentStatus =
  | "confirmed"
  | "pending"
  | "cancelled"
  | "rescheduled"
  | "completed";

export interface Appointment {
  id: string;
  customerName: string;
  customerId: string;
  type: string;
  startAt: string;
  endAt: string;
  status: AppointmentStatus;
  bookedBy: "ai" | "manual";
  confirmationStatus: "sent" | "pending" | "failed";
  doctor: string;
}

export type Channel = "sms" | "whatsapp" | "voicemail";

export interface InboxMessage {
  id: string;
  from: "business" | "customer";
  body: string;
  at: string;
}

export interface Conversation {
  id: string;
  customerName: string;
  phone: string;
  channel: Channel;
  status: "needs_attention" | "open" | "resolved";
  unread: boolean;
  lastAt: string;
  preview: string;
  messages: InboxMessage[];
}

export type KnowledgeType =
  | "website"
  | "pdf"
  | "faq"
  | "text"
  | "url"
  | "drive"
  | "manual";

export interface KnowledgeSource {
  id: string;
  name: string;
  type: KnowledgeType;
  url?: string;
  status: "synced" | "syncing" | "error";
  lastSynced: string;
  indexedItems: number;
  errors?: number;
}

export interface UnansweredQuestion {
  id: string;
  question: string;
  affectedCalls: number;
  at: string;
}

export interface Voice {
  id: string;
  name: string;
  language: string;
  gender: "female" | "male";
}

export interface DayHours {
  day: string;
  open: boolean;
  ranges: { start: string; end: string }[];
}

export interface ReceptionistConfig {
  name: string;
  status: ReceptionistStatus;
  personality: string[];
  voice: Voice;
  languages: { code: string; label: string; enabled: boolean }[];
  skills: { id: string; label: string; enabled: boolean }[];
  businessHours: DayHours[];
  transferRules: string[];
  afterHours: { behavior: string; actions: string[] };
}

export interface SeriesPoint {
  label: string;
  value: number;
  value2?: number;
}

export interface AnalyticsData {
  business: {
    kpis: Kpi[];
    callsTrend: SeriesPoint[];
    funnel: { label: string; value: number }[];
    byIntent: SeriesPoint[];
  };
  quality: {
    kpis: Kpi[];
    accuracyTrend: SeriesPoint[];
    resolution: SeriesPoint[];
    latency: SeriesPoint[];
  };
}

export interface TestScenario {
  id: string;
  label: string;
  description: string;
}

export interface TestResult {
  score: number;
  summary: string;
  checks: { label: string; passed: boolean }[];
  issues: { title: string; detail: string }[];
  transcript: TranscriptSegment[];
}

export type IntegrationCategory =
  | "calendar"
  | "telephony"
  | "messaging"
  | "billing"
  | "ai";

export interface Integration {
  id: string;
  name: string;
  description: string;
  category: IntegrationCategory;
  connected: boolean;
  icon: string;
  lastSync?: string;
}

export interface PhoneNumber {
  id: string;
  number: string;
  business: string;
  status: "active" | "pending" | "failed";
  source: string;
}

export type TeamRole = "owner" | "admin" | "staff" | "viewer" | "member";

export interface TeamMember {
  id: string;
  name: string;
  email: string;
  role: TeamRole;
  status: "active" | "invited";
  lastActive: string;
}

export interface Invoice {
  id: string;
  date: string;
  amount: string;
  status: "paid" | "open" | "overdue";
}

export interface BillingData {
  plan: string;
  price: string;
  billingCycle: string;
  minutesUsed: number;
  minutesIncluded: number;
  messagesUsed: number;
  messagesIncluded: number;
  invoices: Invoice[];
}

export interface SettingsData {
  businessName: string;
  address: string;
  timezone: string;
  currency: string;
  email: string;
  phone: string;
  notifications: { id: string; label: string; description: string; enabled: boolean }[];
}

export interface LiveCallTranscript {
  id: string;
  speaker: "ai" | "caller";
  text: string;
  at: string;
}

export interface LiveCallDetail {
  id: string;
  callerName: string;
  phone: string;
  intent: string;
  sentiment: Sentiment;
  elapsedSec: number;
  startedAt?: string;
  status: "ai_speaking" | "ai_listening" | "ai_processing";
  transcript: LiveCallTranscript[];
  actions: { id: string; label: string; status: ToolStatus; detail?: string }[];
}
