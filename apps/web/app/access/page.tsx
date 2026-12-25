"use client";

import { useState } from "react";

import { useSession } from "@/components/shell";
import { Form, Plate, Resource, useLoad, useT } from "@/components/ui";
import { api } from "@/lib/session";

interface Rule {
  id: string;
  name: string;
  effect: string;
  plate: string | null;
  priority: number;
  valid_from: string | null;
  valid_until: string | null;
  start_time: string | null;
  end_time: string | null;
  weekdays: string | null;
  is_active: boolean;
}

interface Check {
  plate: string;
  outcome: string;
  reason: string;
}

export default function AccessPage() {
  const t = useT();
  const { can } = useSession();
  const { data: branches } = useLoad<{ id: string; name: string }[]>("/branches");
  const [check, setCheck] = useState<Check | null>(null);
  const range = (a: string | null, b: string | null) => (a || b ? `${a ?? "…"} – ${b ?? "…"}` : "—");
  return (
    <>
      <Resource<Rule>
        title="rules"
        path="/access/rules"
        idOf={(r) => r.id}
        canWrite={can("access:write")}
        deletable
        fields={[
          { name: "name", label: "name", required: true },
          { name: "effect", label: "effect", type: "select", options: ["allow", "deny"].map((v) => ({ value: v, label: v })) },
          { name: "plate", label: "plate", hint: "everyRegistered" },
          {
            name: "branch_id",
            label: "branch",
            type: "select",
            createOnly: true,
            options: [{ value: "", label: "allBranches" }, ...(branches ?? []).map((b) => ({ value: b.id, label: b.name }))],
          },
          { name: "priority", label: "priority", type: "number" },
          { name: "valid_from", label: "validFrom", type: "date" },
          { name: "valid_until", label: "validUntil", type: "date" },
          { name: "start_time", label: "startTime", type: "time" },
          { name: "end_time", label: "endTime", type: "time" },
          { name: "weekdays", label: "weekdays" },
          { name: "is_active", label: "active", type: "checkbox", editOnly: true },
        ]}
        columns={[
          { label: "name", render: (r) => r.name },
          { label: "effect", render: (r) => t(r.effect) },
          { label: "plate", render: (r) => (r.plate ? <Plate text={r.plate} /> : "—") },
          { label: "priority", render: (r) => r.priority },
          { label: "validFrom", render: (r) => <bdi dir="ltr">{range(r.valid_from, r.valid_until)}</bdi> },
          { label: "time", render: (r) => <bdi dir="ltr">{range(r.start_time, r.end_time)}</bdi> },
          { label: "weekdays", render: (r) => r.weekdays ?? "—" },
          { label: "state", render: (r) => t(r.is_active ? "active" : "inactive") },
        ]}
      />
      <h2 className="mb-1 text-lg font-semibold">{t("checkPlate")}</h2>
      <p className="mb-3 text-sm text-muted">{t("dryRun")}</p>
      <Form
        fields={[{ name: "plate", label: "plate", required: true }]}
        submitLabel="search"
        onSubmit={async (body) => setCheck(await api<Check>("/access/check", { method: "POST", body }))}
      />
      {check ? (
        <p role="status">
          <Plate text={check.plate} /> <strong>{t(check.outcome)}</strong> — {t(check.reason)}
        </p>
      ) : null}
    </>
  );
}
