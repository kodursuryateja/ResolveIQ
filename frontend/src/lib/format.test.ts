import { describe, expect, it } from "vitest";
import { compactNumber, duration, percent, severityRank, titleCase, truncate } from "./format";

describe("format helpers", () => {
  it("formats durations at each magnitude", () => {
    expect(duration(480)).toBe("480 ms");
    expect(duration(2400)).toBe("2.4 s");
    expect(duration(42_000)).toBe("42 s");
    expect(duration(95_000)).toBe("1m 35s");
    expect(duration(null)).toBe("—");
  });

  it("never fabricates a percentage for unavailable values", () => {
    expect(percent(null)).toBe("Unavailable");
    expect(percent(undefined)).toBe("Unavailable");
    expect(percent(0.734)).toBe("73%");
    expect(percent(0.734, 1)).toBe("73.4%");
  });

  it("humanises snake_case identifiers", () => {
    expect(titleCase("partially_completed")).toBe("Partially Completed");
    expect(titleCase("awaiting_approval")).toBe("Awaiting Approval");
    expect(titleCase(null)).toBe("—");
  });

  it("ranks severity from most to least urgent", () => {
    expect(severityRank("critical")).toBeLessThan(severityRank("high"));
    expect(severityRank("high")).toBeLessThan(severityRank("medium"));
    expect(severityRank("medium")).toBeLessThan(severityRank("low"));
    expect(severityRank("unknown")).toBeGreaterThan(severityRank("low"));
  });

  it("truncates long text without breaking short text", () => {
    expect(truncate("short", 20)).toBe("short");
    expect(truncate("x".repeat(40), 10)).toHaveLength(11);
    expect(truncate("x".repeat(40), 10).endsWith("…")).toBe(true);
  });

  it("formats compact numbers", () => {
    expect(compactNumber(1200)).toMatch(/1[.,]2K/i);
    expect(compactNumber(null)).toBe("—");
  });
});
