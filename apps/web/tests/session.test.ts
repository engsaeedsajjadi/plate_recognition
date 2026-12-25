import { afterEach, describe, expect, it, vi } from "vitest";

import { formBody } from "@/components/ui";
import { api, signIn } from "@/lib/session";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe("session", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("refreshes once when parallel requests get 401, then retries them", async () => {
    let refreshes = 0;
    vi.stubGlobal("navigator", {});
    vi.stubGlobal("window", { localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} } });
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      if (url.endsWith("/auth/login")) return json({ access_token: "old", refresh_token: "r1" });
      if (url.endsWith("/auth/refresh")) {
        refreshes += 1;
        return json({ access_token: "new", refresh_token: "r2" });
      }
      return new Headers(init.headers).get("Authorization") === "Bearer new" ? json({ ok: true }) : json({}, 401);
    });
    await signIn("a@example.test", "password-password");
    await Promise.all([api("/a"), api("/b"), api("/c")]);
    expect(refreshes).toBe(1);
  });
});

describe("formBody", () => {
  const fields = [
    { name: "name", label: "name" },
    { name: "stream_url", label: "streamUrl" },
    { name: "n", label: "n", type: "number" as const },
  ];
  const data = () => {
    const form = new FormData();
    form.set("n", "3");
    return form;
  };

  it("omits empty values when creating", () => {
    expect(formBody(fields, data(), false)).toEqual({ n: 3 });
  });

  it("clears empty values when editing but never the write-only stream URL", () => {
    expect(formBody(fields, data(), true)).toEqual({ name: null, n: 3 });
  });
});
