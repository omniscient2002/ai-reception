import type {
  Accomplishment,
  ActivityPoint,
  AttentionItem,
  Call,
  CallAction,
  CallEvent,
  CallStatus,
  LiveCall,
  OverviewData,
  Sentiment,
  TranscriptSegment,
} from "@/lib/types";

function mulberry32(seed: number) {
  return function () {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const rng = mulberry32(20260830);

function minutesAgo(mins: number): string {
  return new Date(Date.now() - mins * 60_000).toISOString();
}

function makeWaveform(seed: number, n = 140): number[] {
  const r = mulberry32(seed);
  const out: number[] = [];
  for (let i = 0; i < n; i++) {
    const speech = (r() + r() + r()) / 3;
    const gap = r() > 0.88 ? 0.08 : 1;
    out.push(Math.round(Math.min(1, speech * gap * (0.35 + r() * 0.65)) * 100) / 100);
  }
  return out;
}

function transcript(
  seed: number,
  lines: { speaker: "ai" | "caller"; text: string }[],
): TranscriptSegment[] {
  let cursor = 0;
  return lines.map((l, i) => {
    const dur = Math.round(1800 + (l.text.length * 55) + (rng() * 900));
    const seg: TranscriptSegment = {
      id: `${seed}-t${i}`,
      speaker: l.speaker,
      text: l.text,
      startMs: cursor,
      endMs: cursor + dur,
    };
    cursor += dur + 220;
    return seg;
  });
}

const BOOKING_TRANSCRIPT = [
  { speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. I'm the virtual receptionist. How can I help you today?" },
  { speaker: "caller", text: "Hi, I'd like to book an appointment for a checkup." },
  { speaker: "ai", text: "Of course, I can help with that. May I have your name, please?" },
  { speaker: "caller", text: "Sarah Johnson." },
  { speaker: "ai", text: "Thanks, Sarah. Is this a routine checkup and cleaning, or something specific?" },
  { speaker: "caller", text: "Just a routine checkup and cleaning." },
  { speaker: "ai", text: "Got it. Do you have a preferred day or time?" },
  { speaker: "caller", text: "Tuesday afternoon would be great." },
  { speaker: "ai", text: "I found a slot on Tuesday at 3:30 PM with Dr. Mehta. Shall I book that for you?" },
  { speaker: "caller", text: "Yes, please." },
  { speaker: "ai", text: "You're all set. Your appointment is confirmed for Tuesday at 3:30 PM. I'll send a confirmation by SMS." },
  { speaker: "caller", text: "Perfect, thank you so much." },
  { speaker: "ai", text: "You're welcome, Sarah. Have a great day!" },
] as const;

const PRICING_TRANSCRIPT = [
  { speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. How can I help you today?" },
  { speaker: "caller", text: "Hi, I wanted to ask about your cleaning and root canal prices." },
  { speaker: "ai", text: "Happy to help. A dental cleaning starts at ₹800, and a root canal consultation is ₹1,500. Would you like me to share what each includes?" },
  { speaker: "caller", text: "Yes, what's included in the cleaning?" },
  { speaker: "ai", text: "The cleaning includes scaling, polishing, and a quick check. It usually takes about thirty minutes." },
  { speaker: "caller", text: "Okay, and do you have any offers running?" },
  { speaker: "ai", text: "I can note that question for the clinic to confirm, or I can connect you with a staff member for current offers." },
  { speaker: "caller", text: "That's fine, I'll think about it. Thanks." },
  { speaker: "ai", text: "You're welcome! Is there anything else I can help with?" },
] as const;

const AFTERHOURS_TRANSCRIPT = [
  { speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. We're currently closed, but I can take a message for the team." },
  { speaker: "caller", text: "Oh, okay. I need to reschedule my appointment tomorrow." },
  { speaker: "ai", text: "I can note that down. Can I get your name and the appointment time?" },
  { speaker: "caller", text: "Rahul Kumar, it was at 11 AM." },
  { speaker: "ai", text: "Thanks, Rahul. I've noted your request to reschedule your 11 AM appointment. The team will call you in the morning to confirm a new time." },
  { speaker: "caller", text: "Great, thanks." },
  { speaker: "ai", text: "You're welcome. We'll be in touch. Good night!" },
] as const;

function buildCall(input: {
  id: string;
  name: string;
  phone: string;
  status: CallStatus;
  intent: string;
  sentiment: Sentiment;
  agoMin: number;
  durationSec: number;
  summary: string;
  outcomeLabel?: string;
  seed: number;
  transcriptLines: { speaker: "ai" | "caller"; text: string }[];
  events: Omit<CallEvent, "id" | "at">[];
  actions: Omit<CallAction, "id">[];
  tags: string[];
  needsAttention?: boolean;
  customer?: Call["customer"];
  businessOutcome?: Call["businessOutcome"];
  leadQuality?: Call["leadQuality"];
}): Call {
  const startedAt = minutesAgo(input.agoMin);
  const events: CallEvent[] = input.events.map((e, i) => ({
    id: `${input.id}-e${i}`,
    at: new Date(new Date(startedAt).getTime() + i * 9000).toISOString(),
    ...e,
  }));
  const actions: CallAction[] = input.actions.map((a, i) => ({
    id: `${input.id}-a${i}`,
    ...a,
  }));
  return {
    id: input.id,
    callerName: input.name,
    callerPhone: input.phone,
    direction: "inbound",
    status: input.status,
    intent: input.intent as Call["intent"],
    sentiment: input.sentiment,
    leadQuality: input.leadQuality,
    durationSec: input.durationSec,
    startedAt,
    summary: input.summary,
    outcomeLabel: input.outcomeLabel,
    businessOutcome: input.businessOutcome,
    transcript: transcript(input.seed, input.transcriptLines),
    events,
    actions,
    tags: input.tags,
    needsAttention: input.needsAttention,
    waveform: makeWaveform(input.seed),
    customer: input.customer,
  };
}

export const calls: Call[] = [
  buildCall({
    id: "call-001",
    name: "Sarah Johnson",
    phone: "+91 98450 11223",
    status: "completed",
    intent: "Appointment booking",
    sentiment: "positive",
    leadQuality: "high",
    agoMin: 2,
    durationSec: 151,
    summary:
      "Sarah wanted to book a routine checkup and cleaning. The receptionist found an opening Tuesday at 3:30 PM with Dr. Mehta, booked it, and scheduled an SMS confirmation.",
    outcomeLabel: "Appointment booked",
    seed: 11,
    transcriptLines: BOOKING_TRANSCRIPT as unknown as { speaker: "ai" | "caller"; text: string }[],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "Appointment booking" },
      { type: "calendar_searched", label: "Calendar searched", detail: "3 slots found" },
      { type: "appointment_booked", label: "Appointment booked", detail: "Tue 3:30 PM · Dr. Mehta" },
      { type: "confirmation_sent", label: "Confirmation sent", detail: "SMS" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "calendar_lookup", label: "Calendar lookup", status: "success", detail: "Google Calendar · 3 available slots found" },
      { type: "appointment_created", label: "Appointment created", status: "success", detail: "Tue 3:30 PM · Dr. Mehta" },
      { type: "customer_created", label: "Customer created", status: "success", detail: "Sarah Johnson" },
      { type: "sms_confirmation", label: "SMS confirmation sent", status: "success", detail: "+91 98450 11223" },
    ],
    tags: ["new-customer", "checkup"],
    customer: {
      id: "cust-sarah",
      name: "Sarah Johnson",
      isNew: true,
      phone: "+91 98450 11223",
      email: "sarah.j@gmail.com",
      calls: 3,
      appointments: 2,
      value: "₹7,500",
    },
    businessOutcome: {
      intent: "Appointment booking",
      customer: "New customer",
      result: "Appointment successfully booked",
      revenueOpportunity: "₹1,300",
      nextAction: "Send confirmation SMS",
    },
  }),
  buildCall({
    id: "call-002",
    name: "Rahul Kumar",
    phone: "+91 99012 44556",
    status: "completed",
    intent: "Pricing question",
    sentiment: "neutral",
    leadQuality: "medium",
    agoMin: 14,
    durationSec: 128,
    summary:
      "Rahul asked about cleaning and root canal pricing. The receptionist explained the prices, but could not confirm current offers and noted the question for follow-up.",
    outcomeLabel: "Question answered",
    seed: 22,
    transcriptLines: PRICING_TRANSCRIPT as unknown as { speaker: "ai" | "caller"; text: string }[],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "Pricing question" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "knowledge_lookup", label: "Knowledge lookup", status: "success", detail: "Cleaning & root canal pricing" },
      { type: "message_taken", label: "Question noted", status: "success", detail: "Current offers → follow-up" },
    ],
    tags: ["pricing", "cleaning"],
    needsAttention: true,
    customer: {
      id: "cust-rahul",
      name: "Rahul Kumar",
      isNew: false,
      phone: "+91 99012 44556",
      calls: 5,
      appointments: 1,
      value: "₹4,200",
    },
  }),
  buildCall({
    id: "call-003",
    name: "Priya Sharma",
    phone: "+91 98860 77889",
    status: "completed",
    intent: "Reschedule",
    sentiment: "positive",
    leadQuality: "high",
    agoMin: 31,
    durationSec: 96,
    summary:
      "Priya requested to move her Thursday cleaning to Friday morning. The receptionist found a slot, moved the appointment, and sent a new confirmation.",
    outcomeLabel: "Appointment rescheduled",
    seed: 33,
    transcriptLines: BOOKING_TRANSCRIPT as unknown as { speaker: "ai" | "caller"; text: string }[],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "Reschedule" },
      { type: "appointment_booked", label: "Appointment rescheduled", detail: "Fri 11:00 AM" },
      { type: "confirmation_sent", label: "Confirmation sent", detail: "SMS" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "appointment_lookup", label: "Appointment lookup", status: "success" },
      { type: "appointment_updated", label: "Appointment rescheduled", status: "success", detail: "Thu → Fri 11:00 AM" },
      { type: "sms_confirmation", label: "SMS confirmation sent", status: "success" },
    ],
    tags: ["reschedule"],
    customer: {
      id: "cust-priya",
      name: "Priya Sharma",
      isNew: false,
      phone: "+91 98860 77889",
      calls: 4,
      appointments: 3,
      value: "₹12,000",
    },
  }),
  buildCall({
    id: "call-004",
    name: "Amit Patel",
    phone: "+91 98220 33445",
    status: "missed",
    intent: "General question",
    sentiment: "neutral",
    agoMin: 47,
    durationSec: 12,
    summary:
      "The caller disconnected before the conversation began. No intent was captured.",
    seed: 44,
    transcriptLines: [
      { speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. How can I help you today?" },
    ],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "call_completed", label: "Call ended", detail: "Caller disconnected" },
    ],
    actions: [],
    tags: ["missed"],
    needsAttention: true,
    customer: {
      id: "cust-amit",
      name: "Amit Patel",
      isNew: false,
      phone: "+91 98220 33445",
      calls: 2,
      appointments: 0,
      value: "₹0",
    },
  }),
  buildCall({
    id: "call-005",
    name: "Neha Verma",
    phone: "+91 99670 99001",
    status: "completed",
    intent: "Appointment booking",
    sentiment: "positive",
    leadQuality: "high",
    agoMin: 63,
    durationSec: 174,
    summary:
      "Neha booked a consultation for a root canal evaluation on Monday morning. Confirmation was sent by SMS.",
    outcomeLabel: "Appointment booked",
    seed: 55,
    transcriptLines: BOOKING_TRANSCRIPT as unknown as { speaker: "ai" | "caller"; text: string }[],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "Appointment booking" },
      { type: "calendar_searched", label: "Calendar searched", detail: "4 slots found" },
      { type: "appointment_booked", label: "Appointment booked", detail: "Mon 10:00 AM" },
      { type: "confirmation_sent", label: "Confirmation sent", detail: "SMS" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "calendar_lookup", label: "Calendar lookup", status: "success" },
      { type: "appointment_created", label: "Appointment created", status: "success", detail: "Mon 10:00 AM" },
      { type: "customer_created", label: "Customer created", status: "success" },
      { type: "sms_confirmation", label: "SMS confirmation sent", status: "success" },
    ],
    tags: ["new-customer", "consultation"],
    customer: {
      id: "cust-neha",
      name: "Neha Verma",
      isNew: true,
      phone: "+91 99670 99001",
      calls: 1,
      appointments: 1,
      value: "₹3,000",
    },
  }),
  buildCall({
    id: "call-006",
    name: "Vikram Singh",
    phone: "+91 98110 66778",
    status: "transferred",
    intent: "Transfer request",
    sentiment: "neutral",
    agoMin: 89,
    durationSec: 203,
    summary:
      "Vikram asked to speak with a manager about a billing dispute. The receptionist transferred the call to the front desk after summarizing the context.",
    outcomeLabel: "Transferred to staff",
    seed: 66,
    transcriptLines: [
      { speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. How can I help you?" },
      { speaker: "caller", text: "I need to speak to someone about my last invoice, please." },
      { speaker: "ai", text: "I understand. Let me connect you with a staff member who can help with billing." },
      { speaker: "caller", text: "Thanks." },
      { speaker: "ai", text: "I'll transfer you now. A staff member will be with you shortly." },
    ],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "Transfer request" },
      { type: "transferred", label: "Transferred", detail: "Front desk" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "transfer", label: "Call transferred", status: "success", detail: "Front desk" },
    ],
    tags: ["transfer", "billing"],
    customer: {
      id: "cust-vikram",
      name: "Vikram Singh",
      isNew: false,
      phone: "+91 98110 66778",
      calls: 6,
      appointments: 4,
      value: "₹18,500",
    },
  }),
  buildCall({
    id: "call-007",
    name: "Unknown caller",
    phone: "+91 98330 12321",
    status: "failed",
    intent: "General question",
    sentiment: "negative",
    agoMin: 132,
    durationSec: 8,
    summary:
      "The call failed due to a telephony provider error before the conversation could begin.",
    seed: 77,
    transcriptLines: [],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "call_completed", label: "Call failed", detail: "Provider error" },
    ],
    actions: [],
    tags: ["failed"],
    needsAttention: true,
  }),
  buildCall({
    id: "call-008",
    name: "Ananya Rao",
    phone: "+91 98801 55667",
    status: "completed",
    intent: "Lead capture",
    sentiment: "positive",
    leadQuality: "high",
    agoMin: 158,
    durationSec: 142,
    summary:
      "Ananya was calling to learn about root canal treatment. The receptionist captured her details as a qualified lead for follow-up.",
    outcomeLabel: "Lead captured",
    seed: 88,
    transcriptLines: PRICING_TRANSCRIPT as unknown as { speaker: "ai" | "caller"; text: string }[],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "Lead capture" },
      { type: "customer_created", label: "Customer created", detail: "Ananya Rao" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "customer_created", label: "Customer created", status: "success", detail: "Ananya Rao" },
      { type: "lead_flagged", label: "Lead flagged", status: "success", detail: "Root canal · high intent" },
    ],
    tags: ["lead", "root-canal"],
    customer: {
      id: "cust-ananya",
      name: "Ananya Rao",
      isNew: true,
      phone: "+91 98801 55667",
      calls: 1,
      appointments: 0,
      value: "₹0",
    },
  }),
  buildCall({
    id: "call-009",
    name: "Deepak Nair",
    phone: "+91 99900 44550",
    status: "completed",
    intent: "After-hours",
    sentiment: "neutral",
    agoMin: 210,
    durationSec: 87,
    summary:
      "Deepak called after hours to reschedule his morning appointment. The receptionist took a message and the team will follow up in the morning.",
    outcomeLabel: "Message taken",
    seed: 99,
    transcriptLines: AFTERHOURS_TRANSCRIPT as unknown as { speaker: "ai" | "caller"; text: string }[],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "After-hours" },
      { type: "message_taken", label: "Message taken", detail: "Reschedule request" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "message_taken", label: "Message taken", status: "success", detail: "Reschedule 11 AM appointment" },
    ],
    tags: ["after-hours"],
    customer: {
      id: "cust-deepak",
      name: "Deepak Nair",
      isNew: false,
      phone: "+91 99900 44550",
      calls: 3,
      appointments: 2,
      value: "₹6,800",
    },
  }),
  buildCall({
    id: "call-010",
    name: "Kavita Menon",
    phone: "+91 98198 22001",
    status: "completed",
    intent: "Cancellation",
    sentiment: "negative",
    agoMin: 265,
    durationSec: 74,
    summary:
      "Kavita cancelled her Tuesday appointment due to a schedule conflict. The slot was released and a cancellation confirmation was sent.",
    outcomeLabel: "Appointment cancelled",
    seed: 111,
    transcriptLines: [
      { speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. How can I help you?" },
      { speaker: "caller", text: "I need to cancel my appointment on Tuesday." },
      { speaker: "ai", text: "I'm sorry to hear that. I've cancelled your Tuesday appointment. Would you like to rebook for another day?" },
      { speaker: "caller", text: "Not right now, thank you." },
      { speaker: "ai", text: "No problem. I've sent a cancellation confirmation by SMS. Take care!" },
    ],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "Cancellation" },
      { type: "appointment_booked", label: "Appointment cancelled", detail: "Tue 11:30 AM" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "appointment_cancelled", label: "Appointment cancelled", status: "success", detail: "Tue 11:30 AM" },
      { type: "sms_confirmation", label: "Cancellation SMS sent", status: "success" },
    ],
    tags: ["cancellation"],
    customer: {
      id: "cust-kavita",
      name: "Kavita Menon",
      isNew: false,
      phone: "+91 98198 22001",
      calls: 4,
      appointments: 1,
      value: "₹2,000",
    },
  }),
  buildCall({
    id: "call-011",
    name: "Rohan Gupta",
    phone: "+91 99202 88776",
    status: "completed",
    intent: "Appointment booking",
    sentiment: "positive",
    leadQuality: "high",
    agoMin: 320,
    durationSec: 165,
    summary:
      "Rohan booked a dental cleaning for Wednesday. Confirmation was sent and the customer was added to the CRM.",
    outcomeLabel: "Appointment booked",
    seed: 122,
    transcriptLines: BOOKING_TRANSCRIPT as unknown as { speaker: "ai" | "caller"; text: string }[],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "intent_detected", label: "Intent detected", detail: "Appointment booking" },
      { type: "appointment_booked", label: "Appointment booked", detail: "Wed 4:00 PM" },
      { type: "confirmation_sent", label: "Confirmation sent", detail: "SMS" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "calendar_lookup", label: "Calendar lookup", status: "success" },
      { type: "appointment_created", label: "Appointment created", status: "success", detail: "Wed 4:00 PM" },
      { type: "customer_created", label: "Customer created", status: "success" },
      { type: "sms_confirmation", label: "SMS confirmation sent", status: "success" },
    ],
    tags: ["new-customer", "cleaning"],
    customer: {
      id: "cust-rohan",
      name: "Rohan Gupta",
      isNew: true,
      phone: "+91 99202 88776",
      calls: 1,
      appointments: 1,
      value: "₹6,500",
    },
  }),
  buildCall({
    id: "call-012",
    name: "Sneha Iyer",
    phone: "+91 97400 11223",
    status: "voicemail",
    intent: "General question",
    sentiment: "neutral",
    agoMin: 390,
    durationSec: 22,
    summary: "The caller left a voicemail. The message was transcribed and added to the inbox.",
    outcomeLabel: "Voicemail left",
    seed: 133,
    transcriptLines: [
      { speaker: "caller", text: "Hi, this is Sneha. Please call me back about my appointment. Thanks." },
    ],
    events: [
      { type: "call_started", label: "Call started" },
      { type: "message_taken", label: "Voicemail captured", detail: "Callback requested" },
      { type: "call_completed", label: "Call completed" },
    ],
    actions: [
      { type: "voicemail_transcribed", label: "Voicemail transcribed", status: "success" },
    ],
    tags: ["voicemail"],
    customer: {
      id: "cust-sneha",
      name: "Sneha Iyer",
      isNew: false,
      phone: "+91 97400 11223",
      calls: 2,
      appointments: 1,
      value: "₹1,500",
    },
  }),
];

export const liveCalls: LiveCall[] = [
  {
    id: "live-001",
    callerName: "Sarah Johnson",
    intent: "Booking appointment",
    sentiment: "positive",
    elapsedSec: 83,
    status: "ai_speaking",
  },
  {
    id: "live-002",
    callerName: "Rahul Kumar",
    intent: "Asking about pricing",
    sentiment: "neutral",
    elapsedSec: 48,
    status: "ai_listening",
  },
  {
    id: "live-003",
    callerName: "Neha Verma",
    intent: "Rescheduling",
    sentiment: "positive",
    elapsedSec: 21,
    status: "ai_processing",
  },
];

function activitySeries(): ActivityPoint[] {
  const points: ActivityPoint[] = [];
  const now = new Date();
  const start = new Date(now);
  start.setHours(8, 0, 0, 0);
  for (let h = 0; h < 14; h++) {
    const t = new Date(start.getTime() + h * 60 * 60 * 1000);
    const hour = t.getHours();
    const label = `${hour.toString().padStart(2, "0")}:00`;
    const morning = hour < 12;
    const calls = Math.round(2 + rng() * (morning ? 10 : 7));
    const answered = Math.max(0, calls - Math.round(rng() * 1.5));
    const appointments = Math.round(answered * (0.1 + rng() * 0.2));
    points.push({ time: t.toISOString(), label, calls, answered, appointments });
  }
  return points;
}

export const overview: OverviewData = {
  greeting: "Good evening",
  callsToday: 87,
  receptionistStatus: "live",
  kpis: [
    { id: "calls", label: "Calls", value: "87", delta: 12, deltaLabel: "vs yesterday", positiveIsGood: true },
    { id: "answer", label: "Answer rate", value: "98.8%", delta: 1.4, deltaLabel: "vs yesterday", positiveIsGood: true },
    { id: "appointments", label: "Appointments", value: "14", delta: 23, deltaLabel: "vs yesterday", positiveIsGood: true },
    { id: "leads", label: "Leads", value: "21", delta: 9, deltaLabel: "vs yesterday", positiveIsGood: true },
  ],
  activity: activitySeries(),
  accomplishments: [
    { id: "acc-1", label: "appointments booked", count: 14, href: "/appointments", tone: "success" },
    { id: "acc-2", label: "leads captured", count: 21, href: "/customers", tone: "success" },
    { id: "acc-3", label: "calls transferred", count: 9, href: "/calls?status=transferred", tone: "neutral" },
    { id: "acc-4", label: "questions answered", count: 18, href: "/calls", tone: "neutral" },
    { id: "acc-5", label: "messages taken", count: 6, href: "/inbox", tone: "neutral" },
  ] as Accomplishment[],
  attention: [
    {
      id: "att-1",
      severity: "warning",
      title: "Unanswered customer question",
      description: "3 callers asked questions your receptionist couldn't answer.",
      quote: "Do you provide Saturday appointments?",
      timestamp: "2h ago",
      actions: [
        { label: "Review call", kind: "secondary" },
        { label: "Teach receptionist", kind: "primary" },
      ],
    },
    {
      id: "att-2",
      severity: "warning",
      title: "Calls ended before booking",
      description: "2 callers hung up before completing a booking.",
      timestamp: "3h ago",
      actions: [{ label: "Review calls", kind: "primary" }],
    },
    {
      id: "att-3",
      severity: "error",
      title: "Calendar action failed",
      description: "1 booking couldn't sync with Google Calendar.",
      timestamp: "4h ago",
      actions: [
        { label: "Reconnect calendar", kind: "primary" },
        { label: "View details", kind: "secondary" },
      ],
    },
  ] as AttentionItem[],
  liveCalls,
};
