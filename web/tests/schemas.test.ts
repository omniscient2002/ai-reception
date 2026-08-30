import { describe, expect, it } from "vitest";

import {
  RealCallDetailSchema,
  RealCallSchema,
  RealUsageSummarySchema,
  listSchema,
  parseOrThrow,
} from "@/lib/api/schemas";

describe("runtime schemas", () => {
  it("accepts a valid real call", () => {
    const result = RealCallSchema.parse({
      id: "b1300229-0512-4423-89bc-3d121b000549",
      provider_call_id: "01a01acd",
      status: "ENDED",
    });
    expect(result.status).toBe("ENDED");
  });

  it("rejects a call with a non-uuid id", () => {
    expect(() =>
      RealCallSchema.parse({ id: "not-a-uuid", status: "ENDED" }),
    ).toThrow();
  });

  it("accepts a call detail with null transcript", () => {
    expect(
      RealCallDetailSchema.parse({ id: "b1300229-0512-4423-89bc-3d121b000549", status: "ENDED", transcript: null })
        .transcript,
    ).toBeNull();
  });

  it("validates the list envelope", () => {
    const schema = listSchema(RealCallSchema);
    const result = schema.parse({ items: [{ id: "b1300229-0512-4423-89bc-3d121b000549", status: "ENDED" }] });
    expect(result.items).toHaveLength(1);
  });

  it("validates usage summary", () => {
    expect(RealUsageSummarySchema.parse({ minutes: 613, messages: 22 })).toEqual({
      minutes: 613,
      messages: 22,
    });
  });

  it("parseOrThrow throws on invalid data", () => {
    expect(() => parseOrThrow(RealCallSchema, { id: 42 })).toThrow(/validation/i);
  });
});
