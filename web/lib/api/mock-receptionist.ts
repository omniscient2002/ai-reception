import type { ReceptionistConfig } from "@/lib/types";

export const receptionistConfig: ReceptionistConfig = {
  name: "Asha",
  status: "live",
  personality: ["Friendly", "Professional", "Concise"],
  voice: {
    id: "voice-inen-f",
    name: "Aanya",
    language: "Indian English",
    gender: "female",
  },
  languages: [
    { code: "en", label: "English", enabled: true },
    { code: "hi", label: "Hindi", enabled: true },
    { code: "ta", label: "Tamil", enabled: true },
    { code: "te", label: "Telugu", enabled: true },
    { code: "kn", label: "Kannada", enabled: false },
  ],
  skills: [
    { id: "answer-questions", label: "Answer questions", enabled: true },
    { id: "book-appointments", label: "Book appointments", enabled: true },
    { id: "reschedule", label: "Reschedule", enabled: true },
    { id: "take-messages", label: "Take messages", enabled: true },
    { id: "transfer-calls", label: "Transfer calls", enabled: true },
    { id: "capture-leads", label: "Capture leads", enabled: true },
  ],
  businessHours: [
    { day: "Monday", open: true, ranges: [{ start: "09:00", end: "13:00" }, { start: "14:00", end: "18:00" }] },
    { day: "Tuesday", open: true, ranges: [{ start: "09:00", end: "13:00" }, { start: "14:00", end: "18:00" }] },
    { day: "Wednesday", open: true, ranges: [{ start: "09:00", end: "13:00" }, { start: "14:00", end: "18:00" }] },
    { day: "Thursday", open: true, ranges: [{ start: "09:00", end: "13:00" }, { start: "14:00", end: "18:00" }] },
    { day: "Friday", open: true, ranges: [{ start: "09:00", end: "13:00" }, { start: "14:00", end: "18:00" }] },
    { day: "Saturday", open: true, ranges: [{ start: "10:00", end: "14:00" }] },
    { day: "Sunday", open: false, ranges: [] },
  ],
  transferRules: [
    "Transfer to front desk when a caller asks to speak with a manager",
    "Transfer to Dr. Mehta for any post-procedure emergency",
    "Never transfer billing disputes — take a message instead",
  ],
  afterHours: {
    behavior: "Take a message",
    actions: ["Send SMS confirmation", "Create a follow-up task"],
  },
};
