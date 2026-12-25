"use client";

import { useState } from "react";

import { useSession } from "@/components/shell";
import { Button, Resource, useLoad, useT } from "@/components/ui";
import { api } from "@/lib/session";

interface Camera {
  id: string;
  branch_id: string;
  name: string;
  location: string | null;
  direction: string;
  stream_address: string | null;
  is_active: boolean;
  has_stream: boolean;
  connection: string;
}

function TestButton({ id }: { id: string }) {
  const t = useT();
  const [result, setResult] = useState<string | null>(null);
  async function test() {
    setResult("loading");
    try {
      const { ok } = await api<{ ok: boolean }>(`/cameras/${id}/test`, { method: "POST" });
      setResult(ok ? "testOk" : "testFailed");
    } catch (e) {
      setResult((e as Error).message);
    }
  }
  return (
    <span className="flex items-center gap-2">
      <Button onClick={test} disabled={result === "loading"}>{t("testCamera")}</Button>
      {result ? <span role="status">{t(result)}</span> : null}
    </span>
  );
}

export default function CamerasPage() {
  const t = useT();
  const { can } = useSession();
  const { data: branches } = useLoad<{ id: string; name: string }[]>("/branches");
  const branchName = (id: string) => branches?.find((b) => b.id === id)?.name ?? "—";
  return (
    <Resource<Camera>
      title="cameras"
      path="/cameras"
      idOf={(c) => c.id}
      canWrite={can("camera:write")}
      fields={[
        { name: "name", label: "name", required: true },
        { name: "branch_id", label: "branch", type: "select", createOnly: true, options: (branches ?? []).map((b) => ({ value: b.id, label: b.name })) },
        { name: "direction", label: "direction", type: "select", options: ["both", "in", "out"].map((v) => ({ value: v, label: v })) },
        { name: "location", label: "location" },
        { name: "stream_url", label: "streamUrl", hint: "streamHint" },
        { name: "is_active", label: "active", type: "checkbox", editOnly: true },
      ]}
      columns={[
        { label: "name", render: (c) => c.name },
        { label: "branch", render: (c) => branchName(c.branch_id) },
        { label: "direction", render: (c) => t(c.direction) },
        { label: "streamUrl", render: (c) => <bdi dir="ltr">{c.stream_address ?? "—"}</bdi> },
        { label: "state", render: (c) => t(c.is_active ? "active" : "inactive") },
        { label: "connection", render: (c) => t(c.connection) },
        { label: "action", render: (c) => (c.has_stream && can("camera:write") ? <TestButton id={c.id} /> : "—") },
      ]}
    />
  );
}
