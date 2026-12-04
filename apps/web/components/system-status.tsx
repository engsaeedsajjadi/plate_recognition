"use client";

import { useCallback, useEffect, useState } from "react";

import { usePreferences } from "@/components/preferences";
import { fetchReadiness, fetchSystemInfo, type CheckResult, type ReadinessReport, type SystemInfo } from "@/lib/api";

const REFRESH_MS = 10_000;

type State =
  | { kind: "loading" }
  | { kind: "loaded"; report: ReadinessReport; checkedAt: Date }
  | { kind: "unreachable"; checkedAt: Date };

const toneByStatus = {
  ready: "bg-ok/15 text-ok ring-ok/30",
  ok: "bg-ok/15 text-ok ring-ok/30",
  degraded: "bg-warn/15 text-warn ring-warn/30",
  skipped: "bg-surface-2 text-muted ring-line",
  not_ready: "bg-danger/15 text-danger ring-danger/30",
  error: "bg-danger/15 text-danger ring-danger/30",
  unreachable: "bg-danger/15 text-danger ring-danger/30",
} as const;

function Badge({ tone, children }: { tone: keyof typeof toneByStatus; children: React.ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ${toneByStatus[tone]}`}>
      <span aria-hidden className="size-1.5 rounded-full bg-current" />
      {children}
    </span>
  );
}

function CheckRow({ name, check }: { name: string; check: CheckResult }) {
  const { t } = usePreferences();
  return (
    <li className="flex flex-wrap items-start justify-between gap-3 py-3">
      <div className="min-w-0">
        <p className="font-medium">{t.checks[name] ?? name}</p>
        <p className="text-xs text-muted">
          {check.critical ? t.critical : t.optional}
          {check.latency_ms !== null && (
            <>
              {" · "}
              {t.latency}: <span dir="ltr">{check.latency_ms.toFixed(1)}</span> {t.ms}
            </>
          )}
        </p>
        {check.detail && check.status !== "ok" && (
          <p dir="ltr" className="mt-1 break-words text-start font-mono text-xs text-muted">
            {check.detail}
          </p>
        )}
      </div>
      <Badge tone={check.status}>{t[check.status]}</Badge>
    </li>
  );
}

export function SystemStatus() {
  const { t, locale } = usePreferences();
  const [state, setState] = useState<State>({ kind: "loading" });
  const [info, setInfo] = useState<SystemInfo | null>(null);

  const refresh = useCallback(async () => {
    try {
      const report = await fetchReadiness();
      setState({ kind: "loaded", report, checkedAt: new Date() });
    } catch {
      setState({ kind: "unreachable", checkedAt: new Date() });
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch, then polling
    void refresh();
    fetchSystemInfo().then(setInfo, () => setInfo(null));
    const timer = window.setInterval(() => void refresh(), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const overallTone = state.kind === "loaded" ? state.report.status : state.kind === "unreachable" ? "unreachable" : "skipped";
  const overallLabel =
    state.kind === "loaded" ? t[state.report.status] : state.kind === "unreachable" ? t.unreachable : t.checking;

  return (
    <section aria-labelledby="status-title" className="rounded-xl border border-line bg-surface shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <h1 id="status-title" className="text-lg font-semibold">
            {t.systemStatus}
          </h1>
          <p className="text-sm text-muted">{t.systemStatusHint}</p>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-muted">{t.overall}</span>
          <Badge tone={overallTone}>{overallLabel}</Badge>
          <button
            type="button"
            onClick={() => void refresh()}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-accent-ink transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            {t.refresh}
          </button>
        </div>
      </div>

      <div aria-live="polite" className="px-5">
        {state.kind === "loading" && <p className="py-6 text-sm text-muted">{t.checking}</p>}
        {state.kind === "unreachable" && <p className="py-6 text-sm text-danger">{t.unreachable}</p>}
        {state.kind === "loaded" && (
          <ul className="divide-y divide-line">
            {Object.entries(state.report.checks).map(([name, check]) => (
              <CheckRow key={name} name={name} check={check} />
            ))}
          </ul>
        )}
      </div>

      <footer className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line px-5 py-3 text-xs text-muted">
        {state.kind !== "loading" && (
          <span>
            {t.lastChecked}: {state.checkedAt.toLocaleTimeString(locale === "fa" ? "fa-IR" : "en-GB")}
          </span>
        )}
        {info && (
          <>
            <span>
              {t.version}: <span dir="ltr">{info.version}</span>
            </span>
            <span>
              {t.environment}: <span dir="ltr">{info.environment}</span>
            </span>
          </>
        )}
      </footer>
    </section>
  );
}
