import { request } from "./http";
import {
  RealAnalyticsSchema,
  RealAppointmentSchema,
  RealCallDetailSchema,
  RealCallSchema,
  RealConversationDetailSchema,
  RealConversationSchema,
  RealCustomerSchema,
  RealLiveCallSchema,
  RealOverviewSchema,
  RealToolExecutionSchema,
  RealUsageSummarySchema,
  listSchema,
  parseOrThrow,
  type RealAnalytics,
  type RealAppointment,
  type RealCall,
  type RealCallDetail,
  type RealConversation,
  type RealConversationDetail,
  type RealCustomer,
  type RealLiveCall,
  type RealOverview,
  type RealToolExecution,
  type RealUsageSummary,
} from "./schemas";

const BASE = "/api/bff/v1/admin";

function qs(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined) search.set(k, String(v));
  }
  const s = search.toString();
  return s ? `?${s}` : "";
}

export interface ListResult<T> {
  items: T[];
}

export const realApi = {
  async listCalls(limit = 100): Promise<ListResult<RealCall>> {
    const data = await request<unknown>(`${BASE}/calls${qs({ limit })}`);
    return parseOrThrow(listSchema(RealCallSchema), data);
  },

  async getCall(id: string): Promise<RealCallDetail> {
    const data = await request<unknown>(`${BASE}/calls/${id}`);
    return parseOrThrow(RealCallDetailSchema, data);
  },

  async listCustomers(phone?: string): Promise<ListResult<RealCustomer>> {
    const data = await request<unknown>(`${BASE}/customers${qs({ phone })}`);
    return parseOrThrow(listSchema(RealCustomerSchema), data);
  },

  async listAppointments(limit = 100): Promise<ListResult<RealAppointment>> {
    const data = await request<unknown>(`${BASE}/appointments${qs({ limit })}`);
    return parseOrThrow(listSchema(RealAppointmentSchema), data);
  },

  async cancelAppointment(id: string): Promise<{ id: string; status: string }> {
    return request<{ id: string; status: string }>(
      `${BASE}/appointments/${id}/cancel`,
      { method: "POST" },
    );
  },

  async getUsage(): Promise<RealUsageSummary> {
    const data = await request<unknown>(`${BASE}/usage/summary`);
    return parseOrThrow(RealUsageSummarySchema, data);
  },

  async getOverview(): Promise<RealOverview> {
    const data = await request<unknown>(`${BASE}/overview`);
    return parseOrThrow(RealOverviewSchema, data);
  },

  async listLiveCalls(): Promise<ListResult<RealLiveCall>> {
    const data = await request<unknown>(`${BASE}/live`);
    return parseOrThrow(listSchema(RealLiveCallSchema), data);
  },

  async getAnalytics(): Promise<RealAnalytics> {
    const data = await request<unknown>(`${BASE}/analytics/summary`);
    return parseOrThrow(RealAnalyticsSchema, data);
  },

  async listConversations(): Promise<ListResult<RealConversation>> {
    const data = await request<unknown>(`${BASE}/conversations`);
    return parseOrThrow(listSchema(RealConversationSchema), data);
  },

  async getConversation(id: string): Promise<RealConversationDetail> {
    const data = await request<unknown>(`${BASE}/conversations/${id}`);
    return parseOrThrow(RealConversationDetailSchema, data);
  },

  async listToolExecutions(limit = 100): Promise<ListResult<RealToolExecution>> {
    const data = await request<unknown>(`${BASE}/tool-executions${qs({ limit })}`);
    return parseOrThrow(listSchema(RealToolExecutionSchema), data);
  },
};

export type RealApi = typeof realApi;
