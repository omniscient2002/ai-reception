import { describe, expect, it } from "vitest";

import { ApiError, isApiError, isRetryableStatus, mapApiError } from "@/lib/api/errors";

describe("mapApiError", () => {
  it("maps a problem+json body to a normalized ApiError", () => {
    const err = mapApiError(
      403,
      { title: "Forbidden", code: "FORBIDDEN", request_id: "req_1" },
      "req_header",
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(403);
    expect(err.code).toBe("FORBIDDEN");
    expect(err.message).toBe("Forbidden");
    expect(err.requestId).toBe("req_1");
    expect(err.retryable).toBe(false);
  });

  it("falls back to a code derived from the status when the body is empty", () => {
    const err = mapApiError(500, null);
    expect(err.code).toBe("SERVER_ERROR");
    expect(err.retryable).toBe(true);
  });

  it("maps 404 without a body", () => {
    const err = mapApiError(404, null);
    expect(err.code).toBe("NOT_FOUND");
    expect(err.message).toBe("Not found.");
  });

  it("treats network/0 status as retryable", () => {
    const err = mapApiError(0, null);
    expect(err.code).toBe("NETWORK_ERROR");
    expect(err.retryable).toBe(true);
  });
});

describe("isRetryableStatus", () => {
  it("marks 5xx/408/425/429 and 0 as retryable", () => {
    expect(isRetryableStatus(0)).toBe(true);
    expect(isRetryableStatus(429)).toBe(true);
    expect(isRetryableStatus(503)).toBe(true);
    expect(isRetryableStatus(400)).toBe(false);
    expect(isRetryableStatus(403)).toBe(false);
  });
});

describe("isApiError", () => {
  it("detects ApiError instances only", () => {
    expect(isApiError(new ApiError(500, "X", "boom"))).toBe(true);
    expect(isApiError(new Error("boom"))).toBe(false);
  });
});
