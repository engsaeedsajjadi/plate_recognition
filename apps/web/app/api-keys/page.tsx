"use client";

import { useState } from "react";

import { Button, ErrorNote, Form, PageTitle, Table, useDate, useLoad, useT } from "@/components/ui";
import { api } from "@/lib/session";

interface Key {
  id: string;
  name: string;
  prefix: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export default function ApiKeysPage() {
  const t = useT();
  const date = useDate();
  const { data, error, reload } = useLoad<Key[]>("/api-keys");
  const { data: branches } = useLoad<{ id: string; name: string }[]>("/branches");
  const [created, setCreated] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  return (
    <>
      <PageTitle>{t("apiKeys")}</PageTitle>
      <ErrorNote message={error ?? failure} />
      <Form
        fields={[
          { name: "name", label: "name", required: true },
          { name: "branch_id", label: "branch", type: "select", options: (branches ?? []).map((b) => ({ value: b.id, label: b.name })) },
        ]}
        submitLabel="add"
        onSubmit={async (body) => {
          const { key } = await api<{ key: string }>("/api-keys", { method: "POST", body });
          setCreated(key);
          reload();
        }}
      />
      {created ? (
        <div role="status" className="mb-4 rounded-md border border-accent p-3">
          <p className="text-sm">{t("newKey")}</p>
          <code dir="ltr" className="block select-all break-all">{created}</code>
        </div>
      ) : null}
      <Table<Key>
        rows={data}
        rowKey={(k) => k.id}
        columns={[
          { label: "name", render: (k) => k.name },
          { label: "apiKeys", render: (k) => <code dir="ltr">{k.prefix}…</code> },
          { label: "lastUsed", render: (k) => date(k.last_used_at) },
          {
            label: "action",
            render: (k) =>
              k.revoked_at ? (
                date(k.revoked_at)
              ) : (
                <Button
                  variant="danger"
                  onClick={() => {
                    if (!window.confirm(t("confirmRemove"))) return;
                    api(`/api-keys/${k.id}`, { method: "DELETE" }).then(reload, (e: Error) => setFailure(e.message));
                  }}
                >
                  {t("revoke")}
                </Button>
              ),
          },
        ]}
      />
    </>
  );
}
