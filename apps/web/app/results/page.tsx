"use client";

import { useState } from "react";

import { useSession } from "@/components/shell";
import { AuthImage, Button, ErrorNote, inputClass, PageTitle, Plate, Table, useDate, useLoad, useT } from "@/components/ui";
import { api } from "@/lib/session";

interface Result {
  id: string;
  crop_url: string;
  display_text: string;
  final_text: string;
  confidence: number;
  decision: string;
  review_status: string;
  created_at: string;
}

const PAGE = 20;

export default function ResultsPage() {
  const t = useT();
  const date = useDate();
  const { can } = useSession();
  const [plate, setPlate] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [failure, setFailure] = useState<string | null>(null);
  const query = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
  if (plate) query.set("plate", plate);
  if (status) query.set("review_status", status);
  const { data, error, reload } = useLoad<{ items: Result[]; total: number }>(`/recognition/results?${query}`);

  async function review(row: Result, action: "confirm" | "correct" | "reject") {
    const corrected = action === "correct" ? window.prompt(t("correction"), row.final_text) : null;
    if (action === "correct" && !corrected) return;
    try {
      await api(`/recognition/results/${row.id}/review`, { method: "POST", body: { action, corrected_text: corrected } });
      setFailure(null);
      reload();
    } catch (e) {
      setFailure((e as Error).message);
    }
  }

  return (
    <>
      <PageTitle>{t("results")}</PageTitle>
      <div className="mb-4 flex flex-wrap gap-2">
        <input
          aria-label={t("search")}
          placeholder={t("plate")}
          value={plate}
          onChange={(e) => (setPlate(e.target.value), setOffset(0))}
          className={`${inputClass} max-w-48`}
        />
        <select aria-label={t("state")} value={status} onChange={(e) => (setStatus(e.target.value), setOffset(0))} className={`${inputClass} max-w-48`}>
          <option value="">—</option>
          {["pending", "confirmed", "corrected", "rejected", "none"].map((s) => (
            <option key={s} value={s}>
              {t(s)}
            </option>
          ))}
        </select>
      </div>
      <ErrorNote message={error ?? failure} />
      <Table<Result>
        rows={data?.items ?? null}
        rowKey={(r) => r.id}
        columns={[
          { label: "image", render: (r) => <AuthImage url={r.crop_url} alt={t("plate")} className="h-10 w-32 object-contain" /> },
          { label: "plate", render: (r) => <Plate text={r.review_status === "corrected" ? r.final_text : r.display_text} /> },
          { label: "confidence", render: (r) => `${Math.round(r.confidence * 100)}%` },
          { label: "state", render: (r) => `${t(r.decision)} · ${t(r.review_status)}` },
          { label: "time", render: (r) => date(r.created_at) },
          {
            label: "",
            render: (r) =>
              can("recognition:review") ? (
                <span className="flex gap-1">
                  {(["confirm", "correct", "reject"] as const).map((a) => (
                    <Button key={a} variant={a === "reject" ? "danger" : "secondary"} onClick={() => review(r, a)}>
                      {t(a)}
                    </Button>
                  ))}
                </span>
              ) : null,
          },
        ]}
      />
      {data ? (
        <div className="mt-3 flex items-center gap-3 text-sm">
          <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
            {t("previous")}
          </Button>
          <Button disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>
            {t("next")}
          </Button>
          <span className="text-muted">
            {t("total")}: {data.total}
          </span>
        </div>
      ) : null}
    </>
  );
}
