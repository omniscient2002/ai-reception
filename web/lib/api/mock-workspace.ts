import type {
  BillingData,
  Integration,
  LiveCallDetail,
  PhoneNumber,
  SettingsData,
  TeamMember,
} from "@/lib/types";
import { hoursAgo, daysAgo } from "./datetime";

export const integrations: Integration[] = [
  { id: "int-gcal", name: "Google Calendar", description: "Sync appointments and check availability", category: "calendar", connected: true, icon: "calendar", lastSync: "5 min ago" },
  { id: "int-mscal", name: "Microsoft Calendar", description: "Sync with Outlook / Microsoft 365", category: "calendar", connected: false, icon: "microsoft" },
  { id: "int-whatsapp", name: "WhatsApp", description: "Send confirmations and follow-ups", category: "messaging", connected: true, icon: "whatsapp", lastSync: "Connected" },
  { id: "int-razorpay", name: "Razorpay", description: "Payments and billing", category: "billing", connected: false, icon: "razorpay" },
  { id: "int-exotel", name: "Exotel", description: "Voice calls via AgentStream", category: "telephony", connected: true, icon: "phone", lastSync: "Connected" },
  { id: "int-plivo", name: "Plivo", description: "Alternative telephony provider", category: "telephony", connected: false, icon: "plivo" },
  { id: "int-gdrive", name: "Google Drive", description: "Import knowledge documents", category: "ai", connected: false, icon: "drive" },
  { id: "int-sarvam", name: "Sarvam", description: "STT & TTS for Indian languages", category: "ai", connected: true, icon: "sarvam", lastSync: "Connected" },
  { id: "int-deepgram", name: "Deepgram", description: "Streaming speech-to-text", category: "ai", connected: false, icon: "audio" },
  { id: "int-elevenlabs", name: "ElevenLabs", description: "Voice synthesis", category: "ai", connected: false, icon: "audio" },
  { id: "int-gemini", name: "Gemini", description: "LLM for conversation", category: "ai", connected: true, icon: "sparkles", lastSync: "Connected" },
  { id: "int-openai", name: "OpenAI", description: "LLM for conversation", category: "ai", connected: true, icon: "sparkles", lastSync: "Connected" },
];

export const phoneNumbers: PhoneNumber[] = [
  { id: "pn-1", number: "+91 40482 17451", business: "SmileCare Dental — Indiranagar", status: "active", source: "Exotel" },
  { id: "pn-2", number: "+91 80401 55022", business: "SmileCare Dental — Indiranagar", status: "active", source: "Exotel" },
  { id: "pn-3", number: "+91 98450 10001", business: "Unassigned", status: "pending", source: "Plivo" },
];

export const team: TeamMember[] = [
  { id: "tm-1", name: "Aarav Patel", email: "aarav@smilecare.in", role: "owner", status: "active", lastActive: hoursAgo(1) },
  { id: "tm-2", name: "Meera Iyer", email: "meera@smilecare.in", role: "admin", status: "active", lastActive: hoursAgo(3) },
  { id: "tm-3", name: "Ravi Kumar", email: "ravi@smilecare.in", role: "member", status: "active", lastActive: daysAgo(1) },
  { id: "tm-4", name: "Sneha Menon", email: "sneha@smilecare.in", role: "member", status: "invited", lastActive: "Invited" },
];

export const billing: BillingData = {
  plan: "Growth",
  price: "₹4,999",
  billingCycle: "per month",
  minutesUsed: 1840,
  minutesIncluded: 2000,
  messagesUsed: 412,
  messagesIncluded: 1000,
  invoices: [
    { id: "inv-3", date: "Aug 1, 2026", amount: "₹4,999", status: "paid" },
    { id: "inv-2", date: "Jul 1, 2026", amount: "₹4,999", status: "paid" },
    { id: "inv-1", date: "Jun 1, 2026", amount: "₹4,999", status: "paid" },
  ],
};

export const settings: SettingsData = {
  businessName: "SmileCare Dental",
  address: "Indiranagar, Bengaluru",
  timezone: "Asia/Kolkata",
  currency: "INR",
  email: "hello@smilecare.in",
  phone: "+91 98450 00000",
  notifications: [
    { id: "n1", label: "Call summaries", description: "Email a summary after every completed call", enabled: true },
    { id: "n2", label: "Needs attention", description: "Alert when a call needs your attention", enabled: true },
    { id: "n3", label: "Weekly digest", description: "A weekly recap of receptionist activity", enabled: false },
    { id: "n4", label: "Billing alerts", description: "Notify when usage nears plan limits", enabled: true },
  ],
};

export const liveCallDetails: LiveCallDetail[] = [
  {
    id: "live-001",
    callerName: "Sarah Johnson",
    phone: "+91 98450 11223",
    intent: "Booking appointment",
    sentiment: "positive",
    elapsedSec: 83,
    status: "ai_speaking",
    transcript: [
      { id: "t1", speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. How can I help you today?", at: hoursAgo(0) },
      { id: "t2", speaker: "caller", text: "Hi, I'd like to book an appointment for a checkup.", at: hoursAgo(0) },
      { id: "t3", speaker: "ai", text: "Of course. May I have your name, please?", at: hoursAgo(0) },
      { id: "t4", speaker: "caller", text: "Sarah Johnson.", at: hoursAgo(0) },
      { id: "t5", speaker: "ai", text: "Thanks Sarah. I've found a slot on Tuesday at 3:30 PM. Shall I book that for you?", at: hoursAgo(0) },
    ],
    actions: [
      { id: "a1", label: "Calendar lookup", status: "success", detail: "3 slots found" },
      { id: "a2", label: "Intent detected", status: "success", detail: "Appointment booking" },
    ],
  },
  {
    id: "live-002",
    callerName: "Rahul Kumar",
    phone: "+91 99012 44556",
    intent: "Asking about pricing",
    sentiment: "neutral",
    elapsedSec: 48,
    status: "ai_listening",
    transcript: [
      { id: "t1", speaker: "ai", text: "Hi, thanks for calling SmileCare Dental. How can I help you today?", at: hoursAgo(0) },
      { id: "t2", speaker: "caller", text: "Hi, I wanted to ask about your cleaning prices.", at: hoursAgo(0) },
      { id: "t3", speaker: "ai", text: "Happy to help. A dental cleaning starts at ₹800.", at: hoursAgo(0) },
    ],
    actions: [
      { id: "a1", label: "Knowledge lookup", status: "success", detail: "Cleaning pricing" },
    ],
  },
];
