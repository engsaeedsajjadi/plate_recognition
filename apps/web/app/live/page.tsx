"use client";

import { useState } from "react";

import { useSession } from "@/components/shell";
import { Button, ErrorNote, Form, PageTitle, Plate, Table, download, useDate, useLoad, useT } from "@/components/ui";
import { api } from "@/lib/session";

interface PassageEvent {
  id: string;
  plate: string;
  direction: string;
  source: string;
  occurred_at: string;
  outcome: string | null;
  reason: string | null;
}

export default function LivePage() {
  const t = useT();
  const date = useDate();
  const { can } = useSession();
  const { data, error, reload } = useLoad<{ items: PassageEvent[] }>("/events?limit=100", 5000);
  const { data: branches } = useLoad<{ id: string; name: string }[]>("/branches");
  const [failure, setFailure] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const canDecide = can("recognition:review");

  async function override(event: PassageEvent, outcome: "allow" | "deny") {
    const reason = window.prompt(t("overrideReason"))?.trim();
    if (!reason) return;
    try {
      await api("/access/decisions", { method: "POST", body: { event_id: event.id, outcome, reason } });
      setFailure(null);
      reload();
    } catch (e) {
      setFailure((e as Error).message);
    }
  }

  return (
    <>
      <PageTitle
        actions={
          <>
            <Button onClick={() => download("/reports/traffic", "traffic.csv").catch((e: Error) => setFailure(e.message))}>
              {t("exportCsv")}
            </Button>
            {canDecide ? <Button variant="primary" onClick={() => setAdding(!adding)}>{t("manualEvent")}</Button> : null}
          </>
        }
      >
        {t("live")}
      </PageTitle>
      <ErrorNote message={error ?? failure} />
      {adding ? (
        <Form
          fields={[
            { name: "plate", label: "plate", required: true },
            { name: "direction", label: "direction", type: "select", options: ["in", "out"].map((v) => ({ value: v, label: v })) },
            { name: "branch_id", label: "branch", type: "select", options: (branches ?? []).map((b) => ({ value: b.id, label: b.name })) },
          ]}
          submitLabel="add"
          onCancel={() => setAdding(false)}
          onSubmit={async (body) => {
            await api("/events", { method: "POST", body });
            setAdding(false);
            reload();
          }}
        />
      ) : null}
      <Table<PassageEvent>
        rows={data?.items ?? null}
        rowKey={(e) => e.id}
        columns={[
          { label: "time", render: (e) => date(e.occurred_at) },
          { label: "plate", render: (e) => <Plate text={e.plate} /> },
          { label: "direction", render: (e) => t(e.direction) },
          { label: "source", render: (e) => t(e.source === "camera" ? "camera_source" : e.source) },
          { label: "result", render: (e) => <strong className={e.outcome === "deny" ? "text-danger" : ""}>{e.outcome ? t(e.outcome === "manual" ? "manual_check" : e.outcome) : "—"}</strong> },
          // automatic decisions carry a code; operator decisions carry free text
          { label: "reason", render: (e) => (e.reason ? t(e.reason) : "—") },
          {
            label: "action",
            render: (e) =>
              canDecide ? (
                <span className="flex gap-1">
                  <Button onClick={() => override(e, "allow")}>{t("overrideAllow")}</Button>
                  <Button variant="danger" onClick={() => override(e, "deny")}>{t("overrideDeny")}</Button>
                </span>
              ) : null,
          },
        ]}
      />
    </>
  );
}
