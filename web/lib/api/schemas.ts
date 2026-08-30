import { z } from "zod";

const Uuid = z.string().uuid();

export const RealAppointmentSchema = z.object({
  id: Uuid,
  status: z.string(),
  start_at: z.string(),
  end_at: z.string(),
  confirmation_code: z.string().nullable().optional(),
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
