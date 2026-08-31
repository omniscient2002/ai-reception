import { request } from "./http";
import {
  RealAnalyticsSchema,
  RealAppointmentSchema,
  RealBillingSchema,
  RealCallDetailSchema,
  RealCallSchema,
  RealConversationDetailSchema,
  RealConversationSchema,
  RealCustomerSchema,
  RealIntegrationSchema,
  RealLiveCallSchema,
  RealMeSchema,
  RealOverviewSchema,
  RealPhoneNumberSchema,
  RealReceptionistConfigSchema,
  RealReceptionistVersionSchema,
  RealSettingsSchema,
  RealTeamMemberSchema,
  RealTestRunSchema,
  RealToolExecutionSchema,
  RealUsageSummarySchema,
  listSchema,
  parseOrThrow,
  type RealAnalytics,
  type RealAppointment,
  type RealBilling,
  type RealCall,
  type RealCallDetail,
  type RealConversation,
  type RealConversationDetail,
  type RealCustomer,
  type RealIntegration,
  type RealLiveCall,
  type RealMe,
  type RealOverview,
  type RealPhoneNumber,
  type RealReceptionistConfig,
  type RealReceptionistVersion,
  type RealSettings,
  type RealTeamMember,
  type RealTestRun,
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

  async me(): Promise<RealMe> {
    const data = await request<unknown>(`${BASE}/me`);
    return parseOrThrow(RealMeSchema, data);
  },

  async listTeam(): Promise<ListResult<RealTeamMember>> {
    const data = await request<unknown>(`${BASE}/team`);
    return parseOrThrow(listSchema(RealTeamMemberSchema), data);
  },

  async listPhoneNumbers(): Promise<ListResult<RealPhoneNumber>> {
    const data = await request<unknown>(`${BASE}/phone-numbers`);
    return parseOrThrow(listSchema(RealPhoneNumberSchema), data);
  },

  async getBilling(): Promise<RealBilling> {
    const data = await request<unknown>(`${BASE}/billing`);
    return parseOrThrow(RealBillingSchema, data);
  },

  async getSettings(): Promise<RealSettings> {
    const data = await request<unknown>(`${BASE}/settings`);
    return parseOrThrow(RealSettingsSchema, data);
  },

  async listIntegrations(): Promise<ListResult<RealIntegration>> {
    const data = await request<unknown>(`${BASE}/integrations`);
    return parseOrThrow(listSchema(RealIntegrationSchema), data);
  },

  async getReceptionistConfig(): Promise<RealReceptionistConfig> {
    const data = await request<unknown>(`${BASE}/receptionist`);
    return parseOrThrow(RealReceptionistConfigSchema, data);
  },

  async listReceptionistVersions(): Promise<ListResult<RealReceptionistVersion>> {
    const data = await request<unknown>(`${BASE}/receptionist/versions`);
    return parseOrThrow(listSchema(RealReceptionistVersionSchema), data);
  },

  async saveReceptionistDraft(config: unknown): Promise<RealReceptionistVersion> {
    const data = await request<unknown>(`${BASE}/receptionist/draft`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ config }),
    });
    return parseOrThrow(RealReceptionistVersionSchema, data);
  },

  async publishReceptionist(): Promise<RealReceptionistVersion> {
    const data = await request<unknown>(`${BASE}/receptionist/publish`, { method: "POST" });
    return parseOrThrow(RealReceptionistVersionSchema, data);
  },

  async rollbackReceptionist(versionId: string): Promise<RealReceptionistVersion> {
    const data = await request<unknown>(`${BASE}/receptionist/versions/${versionId}/rollback`, {
      method: "POST",
    });
    return parseOrThrow(RealReceptionistVersionSchema, data);
  },

  async createReceptionistTestRun(body: {
    version_id: string;
    scenario_id: string;
    input?: string;
    idempotency_key?: string;
  }): Promise<RealTestRun> {
    const data = await request<unknown>(`${BASE}/receptionist/test-runs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return parseOrThrow(RealTestRunSchema, data);
  },

  async listReceptionistTestRuns(): Promise<ListResult<RealTestRun>> {
    const data = await request<unknown>(`${BASE}/receptionist/test-runs`);
    return parseOrThrow(listSchema(RealTestRunSchema), data);
  },

  async getReceptionistTestRun(id: string): Promise<RealTestRun> {
    const data = await request<unknown>(`${BASE}/receptionist/test-runs/${id}`);
    return parseOrThrow(RealTestRunSchema, data);
  },

  async cancelReceptionistTestRun(id: string): Promise<RealTestRun> {
    const data = await request<unknown>(`${BASE}/receptionist/test-runs/${id}/cancel`, {
      method: "POST",
    });
    return parseOrThrow(RealTestRunSchema, data);
  },

  async listToolExecutions(limit = 100): Promise<ListResult<RealToolExecution>> {
    const data = await request<unknown>(`${BASE}/tool-executions${qs({ limit })}`);
    return parseOrThrow(listSchema(RealToolExecutionSchema), data);
  },
};

export type RealApi = typeof realApi;
