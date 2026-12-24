"use client";

import { useState, type FormEvent } from "react";

import { AuthImage, Button, ErrorNote, inputClass, PageTitle, Plate, useT } from "@/components/ui";
import { api } from "@/lib/session";

interface Run {
  status: string;
  error: { message: string } | null;
  results: { id: string; crop_url: string; display_text: string; confidence: number; decision: string }[];
}

export default function RecognizePage() {
  const t = useT();
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    setRun(null);
    try {
      setRun(await api<Run>("/recognition/image", { method: "POST", form }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageTitle>{t("recognize")}</PageTitle>
      <form onSubmit={submit} className="mb-5 flex flex-wrap items-end gap-3 rounded-lg border border-line bg-surface p-4">
        <label className="min-w-64 flex-1 text-sm">
          <span className="mb-1 block text-muted">{t("image")}</span>
          <input type="file" name="file" accept="image/jpeg,image/png,image/webp,image/bmp" required className={inputClass} />
        </label>
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? t("processing") : t("run")}
        </Button>
      </form>
      <ErrorNote message={error ?? run?.error?.message ?? null} />
      {run?.status === "queued" || run?.status === "processing" ? <p>{t("queued")}</p> : null}
      {run?.status === "completed" && run.results.length === 0 ? <p>{t("noPlate")}</p> : null}
      <ul className="grid gap-3 sm:grid-cols-2">
        {run?.results.map((r) => (
          <li key={r.id} className="rounded-lg border border-line bg-surface p-4">
            <AuthImage url={r.crop_url} alt={t("plate")} className="mb-3 h-20 w-full object-contain" />
            <p className="mb-1 text-lg">
              <Plate text={r.display_text} />
            </p>
            <p className="text-sm text-muted">
              {t("confidence")}: {Math.round(r.confidence * 100)}% · {t(r.decision)}
            </p>
          </li>
        ))}
      </ul>
    </>
  );
}
