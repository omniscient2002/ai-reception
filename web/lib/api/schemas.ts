import { z } from "zod";

const Uuid = z.string().uuid();

export const RealAppointmentSchema = z.object({
  id: Uuid,
  status: z.string(),
  start_at: z.string(),
  end_at: z.string(),
  confirmation_code: z.string().nullable().optional(),
  customer_name: z.string().nullable().optional(),
  service_name: z.string().nullable().optional(),
  doctor_name: z.string().nullable().optional(),
  booked_by: z.string().nullable().optional(),
  confirmation_status: z.string().nullable().optional(),
});
export type RealAppointment = z.infer<typeof RealAppointmentSchema>;

export const RealCallSchema = z.object({
  id: Uuid,
  provider_call_id: z.string().nullable().optional(),
  status: z.string(),
  direction: z.string().nullable().optional(),
  caller_phone_e164: z.string().nullable().optional(),
  caller_name: z.string().nullable().optional(),
  started_at: z.string().nullable().optional(),
  ended_at: z.string().nullable().optional(),
  duration_seconds: z.number().nullable().optional(),
  outcome: z.string().nullable().optional(),
  summary: z.string().nullable().optional(),
});
export type RealCall = z.infer<typeof RealCallSchema>;

export const RealCallDetailSchema = RealCallSchema.extend({
  transcript: z.string().nullable().optional(),
});
export type RealCallDetail = z.infer<typeof RealCallDetailSchema>;

export const RealCustomerSchema = z.object({
  id: Uuid,
  name: z.string(),
  phone_e164: z.string(),
  created_at: z.string().nullable().optional(),
  notes: z.string().nullable().optional(),
  calls_count: z.number().nullable().optional(),
  appointments_count: z.number().nullable().optional(),
});
export type RealCustomer = z.infer<typeof RealCustomerSchema>;

export const RealUsageSummarySchema = z.object({
  minutes: z.number(),
  messages: z.number(),
});
export type RealUsageSummary = z.infer<typeof RealUsageSummarySchema>;

export const RealLiveCallSchema = z.object({
  id: Uuid,
  caller_name: z.string().nullable().optional(),
  caller_phone_e164: z.string().nullable().optional(),
  status: z.string(),
  started_at: z.string().nullable().optional(),
  elapsed_seconds: z.number(),
});
export type RealLiveCall = z.infer<typeof RealLiveCallSchema>;

export const RealLiveSnapshotSchema = z.object({
  type: z.literal("snapshot"),
  items: z.array(RealLiveCallSchema),
});
export type RealLiveSnapshot = z.infer<typeof RealLiveSnapshotSchema>;

export const RealConversationSchema = z.object({
  id: Uuid,
  customer_name: z.string().nullable().optional(),
  customer_phone: z.string().nullable().optional(),
  channel: z.string(),
  state: z.string().nullable().optional(),
  started_at: z.string().nullable().optional(),
  ended_at: z.string().nullable().optional(),
  status: z.string().nullable().optional(),
});
export type RealConversation = z.infer<typeof RealConversationSchema>;

export const RealMessageSchema = z.object({
  id: Uuid,
  direction: z.string(),
  body: z.string().nullable().optional(),
  channel: z.string(),
  created_at: z.string().nullable().optional(),
});

export const RealConversationDetailSchema = RealConversationSchema.extend({
  transcript: z.string().nullable().optional(),
  messages: z.array(RealMessageSchema),
});
export type RealConversationDetail = z.infer<typeof RealConversationDetailSchema>;

export const RealMeSchema = z.object({
  role: z.string(),
  permissions: z.array(z.string()),
  user_id: z.string().nullable().optional(),
});
export type RealMe = z.infer<typeof RealMeSchema>;

export const RealTeamMemberSchema = z.object({
  id: Uuid,
  user_id: Uuid,
  name: z.string(),
  email: z.string().nullable().optional(),
  role: z.string(),
  status: z.string(),
});
export type RealTeamMember = z.infer<typeof RealTeamMemberSchema>;

export const RealPhoneNumberSchema = z.object({
  id: Uuid,
  number: z.string(),
  provider: z.string(),
  status: z.string(),
  business: z.string().nullable().optional(),
});
export type RealPhoneNumber = z.infer<typeof RealPhoneNumberSchema>;

export const RealBillingSchema = z.object({
  plan: z.string(),
  status: z.string(),
  minutes_used: z.number(),
  invoices: z.array(
    z.object({
      id: Uuid,
      amount_paise: z.number(),
      status: z.string(),
      issued_at: z.string().nullable().optional(),
    }),
  ),
});
export type RealBilling = z.infer<typeof RealBillingSchema>;

export const RealSettingsSchema = z.object({
  business_name: z.string().nullable().optional(),
  tenant_name: z.string().nullable().optional(),
  timezone: z.string().nullable().optional(),
  phone: z.string().nullable().optional(),
  currency: z.string().nullable().optional(),
});
export type RealSettings = z.infer<typeof RealSettingsSchema>;

export const RealIntegrationSchema = z.object({
  id: Uuid,
  provider: z.string(),
  status: z.string(),
  calendar_id: z.string(),
  conflict_mode: z.string(),
});
export type RealIntegration = z.infer<typeof RealIntegrationSchema>;

export const RealReceptionistConfigSchema = z.object({
  name: z.string(),
  persona: z.string().nullable().optional(),
  languages: z.array(z.string()),
  handoff_number: z.string().nullable().optional(),
  status: z.string(),
  business_hours: z.array(
    z.object({
      day: z.string(),
      open: z.boolean(),
      ranges: z.array(z.object({ start: z.string(), end: z.string() })),
    }),
  ),
  services: z.array(
    z.object({ name: z.string(), duration_min: z.number(), price_paise: z.number().nullable().optional() }),
  ),
});
export type RealReceptionistConfig = z.infer<typeof RealReceptionistConfigSchema>;

export const RealReceptionistVersionSchema = z.object({
  id: Uuid,
  status: z.string(),
  config: z.unknown(),
  created_by: z.string().nullable().optional(),
  created_at: z.string().nullable().optional(),
  published_at: z.string().nullable().optional(),
});
export type RealReceptionistVersion = z.infer<typeof RealReceptionistVersionSchema>;

export const RealTestResultSchema = z.object({
  overall: z.string(),
  score: z.number(),
  checks: z.array(
    z.object({
      name: z.string(),
      status: z.string(),
      expected: z.unknown().optional(),
      actual: z.unknown().optional(),
    }),
  ),
  latency_ms: z.number().optional(),
  scenario: z.string().optional(),
  summary: z.string().optional(),
  transcript: z.array(z.object({ speaker: z.string(), text: z.string() })).optional(),
  actions: z.array(z.object({ tool: z.string(), arguments: z.string().optional() })).optional(),
  guarded: z.boolean().optional(),
  execution_mode: z.string().optional(),
});
export type RealTestResult = z.infer<typeof RealTestResultSchema>;

export const RealTestRunSchema = z.object({
  id: Uuid,
  receptionist_version_id: Uuid,
  scenario_id: z.string(),
  input: z.string().nullable().optional(),
  status: z.string(),
  error_code: z.string().nullable().optional(),
  error_message: z.string().nullable().optional(),
  result: RealTestResultSchema.nullable().optional(),
  created_at: z.string().nullable().optional(),
  started_at: z.string().nullable().optional(),
  completed_at: z.string().nullable().optional(),
});
export type RealTestRun = z.infer<typeof RealTestRunSchema>;

export const RealAnalyticsSchema = z.object({
  period_days: z.number(),
  calls_total: z.number(),
  calls_delta_pct: z.number().nullable(),
  appointments_total: z.number(),
  appointments_delta_pct: z.number().nullable(),
  conversion_pct: z.number().nullable(),
  revenue_paise: z.number(),
  failed_actions: z.number(),
  avg_tool_latency_ms: z.number().nullable(),
  calls_trend: z.array(z.object({ label: z.string(), calls: z.number() })),
  funnel: z.array(z.object({ label: z.string(), value: z.number() })),
});
export type RealAnalytics = z.infer<typeof RealAnalyticsSchema>;

export const RealOverviewSchema = z.object({
  calls_today: z.number(),
  answer_rate_pct: z.number().nullable(),
  appointments_today: z.number(),
  leads_today: z.number(),
  live_calls: z.number(),
  deltas: z.object({
    calls: z.number().nullable(),
    answer_rate: z.number().nullable(),
    appointments: z.number().nullable(),
    leads: z.number().nullable(),
  }),
  activity: z.array(
    z.object({
      hour: z.number(),
      calls: z.number(),
      answered: z.number(),
      appointments: z.number(),
    }),
  ),
});
export type RealOverview = z.infer<typeof RealOverviewSchema>;

export const RealToolExecutionSchema = z.object({
  id: Uuid,
  tool_name: z.string(),
  status: z.string(),
  result: z.unknown().nullable().optional(),
});
export type RealToolExecution = z.infer<typeof RealToolExecutionSchema>;

export function listSchema<T extends z.ZodTypeAny>(item: T) {
  return z.object({ items: z.array(item) });
}

export function parseOrThrow<T>(schema: z.ZodType<T>, data: unknown): T {
  const result = schema.safeParse(data);
  if (!result.success) {
    throw new Error(`Backend response failed validation: ${result.error.message}`);
  }
  return result.data;
}
