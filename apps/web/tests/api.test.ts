import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, fetchReadiness, fetchSystemInfo } from "@/lib/api";

const report = { status: "not_ready", checks: { redis: { status: "error", critical: true, latency_ms: 1, detail: "x" } } };

function mockFetch(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
}

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("returns the readiness report even when the API answers 503", async () => {
    mockFetch(503, report);
    await expect(fetchReadiness()).resolves.toEqual(report);
  });

  it("calls the versioned, same-origin endpoint", async () => {
    mockFetch(200, report);
    await fetchReadiness();
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe("/api/v1/health/ready");
  });

  it("throws ApiError for other failures", async () => {
    mockFetch(500, { error: {} });
    await expect(fetchSystemInfo()).rejects.toBeInstanceOf(ApiError);
  });
});
