import { describe, expect, it } from "vitest";

import {
  formatDuration,
  formatInr,
  formatPhone,
  initials,
} from "@/lib/format";

describe("formatInr", () => {
  it("formats INR with grouping and no decimals", () => {
    expect(formatInr(2500)).toBe("₹2,500");
    expect(formatInr(100000)).toBe("₹1,00,000");
  });
});

describe("formatDuration", () => {
  it("formats minutes and seconds", () => {
    expect(formatDuration(151)).toBe("2m 31s");
    expect(formatDuration(45)).toBe("45s");
    expect(formatDuration(30)).toBe("30s");
  });
});

describe("formatPhone", () => {
  it("formats a 13-digit Indian E.164", () => {
    expect(formatPhone("+919845011223")).toBe("+91 98450 11223");
  });
  it("passes through non-Indian numbers unchanged", () => {
    expect(formatPhone("+14155551234")).toBe("+14155551234");
  });
});

describe("initials", () => {
  it("returns up to two initials", () => {
    expect(initials("Sarah Johnson")).toBe("SJ");
    expect(initials("Asha")).toBe("A");
    expect(initials("")).toBe("");
  });
});
