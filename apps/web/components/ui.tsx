"use client";

import { useCallback, useEffect, useState, type ButtonHTMLAttributes, type FormEvent, type ReactNode } from "react";

import { usePreferences } from "@/components/preferences";
import { plateSegments } from "@/lib/plate";
import { api, apiFetch } from "@/lib/session";
import { S, type StringKey } from "@/lib/strings";

export function useT() {
  const { locale } = usePreferences();
  return useCallback(
    (key: string) => {
      const entry = S[key as StringKey];
      return entry ? entry[locale === "fa" ? 0 : 1] : key;
    },
    [locale],
  );
}

export function useDate() {
  const { locale } = usePreferences();
  return (value: string | null) =>
    value ? new Date(value).toLocaleString(locale === "fa" ? "fa-IR" : "en-GB", { dateStyle: "short", timeStyle: "medium" }) : "—";
}

/** Load a GET endpoint; `reload` fetches it again. */
export function useLoad<T>(path: string | null, intervalMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!path) return;
    let stale = false;
    const load = () =>
      api<T>(path).then(
        (value) => {
          if (!stale) {
            setData(value);
            setError(null);
          }
        },
        (e: Error) => !stale && setError(e.message),
      );
    void load();
    const timer = intervalMs ? window.setInterval(load, intervalMs) : undefined;
    return () => {
      stale = true;
      window.clearInterval(timer);
    };
  }, [path, version, intervalMs]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, reload };
}

export const inputClass =
  "w-full rounded-md border border-line bg-surface px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-accent";

export function Button({ variant = "secondary", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" }) {
  const styles = {
    primary: "bg-accent text-accent-ink border-accent",
    secondary: "border-line hover:bg-surface-2",
    danger: "border-line text-danger hover:bg-surface-2",
  }[variant];
  return (
    <button
      type="button"
      {...props}
      className={`rounded-md border px-3 py-1.5 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50 ${styles}`}
    />
  );
}

export function PageTitle({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-xl font-semibold">{children}</h1>
      <div className="flex gap-2">{actions}</div>
    </div>
  );
}

export function ErrorNote({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className="mb-4 rounded-md border border-danger px-3 py-2 text-sm text-danger">
      {message}
    </p>
  ) : null;
}

export interface Column<R> {
  label: string;
  render: (row: R) => ReactNode;
}

export function Table<R>({ columns, rows, rowKey }: { columns: Column<R>[]; rows: R[] | null; rowKey: (row: R) => string }) {
  const t = useT();
  if (rows === null) return <p className="text-muted">{t("loading")}</p>;
  if (rows.length === 0) return <p className="text-muted">{t("empty")}</p>;
  return (
    <div className="overflow-x-auto rounded-lg border border-line bg-surface">
      <table className="w-full text-sm">
        <thead className="border-b border-line text-muted">
          <tr>
            {columns.map((c) => (
              <th key={c.label} className="whitespace-nowrap px-3 py-2 text-start font-medium">
                {c.label ? t(c.label) : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} className="border-b border-line last:border-0">
              {columns.map((c) => (
                <td key={c.label} className="px-3 py-2 align-middle">
                  {c.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface Field {
  name: string;
  label: string;
  type?: "text" | "email" | "password" | "number" | "select" | "textarea" | "checkbox" | "date" | "time";
  required?: boolean;
  options?: { value: string; label: string }[];
  hint?: string;
  /** Only offered when creating. */
  createOnly?: boolean;
  /** Only offered when editing. */
  editOnly?: boolean;
}

/** Turn form values into a JSON body. Empty optional inputs are omitted (create) or sent as null (edit). */
export function formBody(fields: Field[], data: FormData, editing: boolean): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  for (const f of fields) {
    if (f.type === "checkbox") {
      body[f.name] = data.get(f.name) === "on";
      continue;
    }
    const raw = String(data.get(f.name) ?? "").trim();
    if (raw === "") {
      // Write-only secrets are never cleared by leaving them empty.
      if (editing && f.name !== "stream_url") body[f.name] = null;
    } else body[f.name] = f.type === "number" ? Number(raw) : raw;
  }
  return body;
}

export function Form({
  fields,
  initial,
  editing = false,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  fields: Field[];
  initial?: Record<string, unknown>;
  editing?: boolean;
  submitLabel: string;
  onSubmit: (body: Record<string, unknown>) => Promise<void>;
  onCancel?: () => void;
}) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shown = fields.filter((f) => (editing ? !f.createOnly : !f.editOnly));

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError(null);
    try {
      await onSubmit(formBody(shown, new FormData(form), editing));
      if (!editing) form.reset();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mb-5 rounded-lg border border-line bg-surface p-4">
      <ErrorNote message={error} />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((f) => {
          const value = initial?.[f.name];
          const common = { name: f.name, required: f.required && !editing, className: inputClass };
          return (
            <label key={f.name} className="block text-sm">
              <span className="mb-1 block text-muted">{t(f.label)}</span>
              {f.type === "select" ? (
                <select {...common} defaultValue={String(value ?? f.options?.[0]?.value ?? "")}>
                  {f.options?.map((o) => (
                    <option key={o.value} value={o.value}>
                      {t(o.label)}
                    </option>
                  ))}
                </select>
              ) : f.type === "textarea" ? (
                <textarea {...common} defaultValue={String(value ?? "")} rows={2} />
              ) : f.type === "checkbox" ? (
                <input type="checkbox" name={f.name} defaultChecked={value !== false} className="h-5 w-5" />
              ) : (
                <input {...common} type={f.type ?? "text"} step={f.type === "number" ? "any" : undefined} defaultValue={String(value ?? "")} />
              )}
              {f.hint ? <span className="mt-1 block text-xs text-muted">{t(f.hint)}</span> : null}
            </label>
          );
        })}
      </div>
      <div className="mt-4 flex gap-2">
        <Button type="submit" variant="primary" disabled={busy}>
          {t(submitLabel)}
        </Button>
        {onCancel ? <Button onClick={onCancel}>{t("cancel")}</Button> : null}
      </div>
    </form>
  );
}

/** List + create + edit + delete for one REST collection. */
export function Resource<R extends object>({
  title,
  path,
  listPath,
  fields,
  columns,
  idOf,
  canWrite,
  editable = true,
  deletable = false,
  actions,
}: {
  title: string;
  path: string;
  listPath?: string;
  fields: Field[];
  columns: Column<R>[];
  idOf: (row: R) => string;
  canWrite: boolean;
  editable?: boolean;
  deletable?: boolean;
  actions?: ReactNode;
}) {
  const t = useT();
  const { data, error, reload } = useLoad<R[] | { items: R[] }>(listPath ?? path);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<R | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const rows = data === null ? null : Array.isArray(data) ? data : data.items;

  async function remove(row: R) {
    if (!window.confirm(t("confirmRemove"))) return;
    try {
      await api(`${path}/${idOf(row)}`, { method: "DELETE" });
      setFailure(null);
      reload();
    } catch (e) {
      setFailure((e as Error).message);
    }
  }

  const all: Column<R>[] =
    canWrite && (editable || deletable)
      ? [
          ...columns,
          {
            label: "",
            render: (row) => (
              <span className="flex justify-end gap-1">
                {editable ? (
                  <Button onClick={() => (setEditing(row), setAdding(false))}>{t("edit")}</Button>
                ) : null}
                {deletable ? (
                  <Button variant="danger" onClick={() => remove(row)}>
                    {t("remove")}
                  </Button>
                ) : null}
              </span>
            ),
          },
        ]
      : columns;

  return (
    <section className="mb-8">
      <PageTitle
        actions={
          <>
            {actions}
            {canWrite && fields.length > 0 ? (
              <Button variant="primary" onClick={() => (setAdding(!adding), setEditing(null))}>
                {t("add")}
              </Button>
            ) : null}
          </>
        }
      >
        {t(title)}
      </PageTitle>
      <ErrorNote message={error ?? failure} />
      {adding ? (
        <Form
          fields={fields}
          submitLabel="add"
          onCancel={() => setAdding(false)}
          onSubmit={async (body) => {
            await api(path, { method: "POST", body });
            setAdding(false);
            reload();
          }}
        />
      ) : null}
      {editing ? (
        <Form
          key={idOf(editing)}
          fields={fields}
          initial={editing as Record<string, unknown>}
          editing
          submitLabel="save"
          onCancel={() => setEditing(null)}
          onSubmit={async (body) => {
            await api(`${path}/${idOf(editing)}`, { method: "PATCH", body });
            setEditing(null);
            reload();
          }}
        />
      ) : null}
      <Table columns={all} rows={rows} rowKey={idOf} />
    </section>
  );
}

/** <img> for endpoints that need the Authorization header. */
export function AuthImage({ url, alt, className }: { url: string; alt: string; className?: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let objectUrl: string | null = null;
    let stale = false;
    void apiFetch(url.replace(/^\/api\/v1/, "")).then(async (response) => {
      if (!response.ok || stale) return;
      objectUrl = URL.createObjectURL(await response.blob());
      if (!stale) setSrc(objectUrl);
    });
    return () => {
      stale = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);
  // eslint-disable-next-line @next/next/no-img-element -- blob URL, not optimisable
  return src ? <img src={src} alt={alt} className={className} /> : <span className={`inline-block bg-surface-2 ${className ?? ""}`} />;
}

export function Plate({ text }: { text: string }) {
  return (
    <span dir="ltr" className="inline-flex items-baseline gap-1.5 whitespace-nowrap rounded border-2 border-ink/60 px-2 py-0.5 font-bold tracking-wide">
      {text
        ? plateSegments(text).map((segment, i) => (
            <bdi key={i} className={i === 3 ? "border-s-2 border-ink/60 ps-1.5" : undefined}>
              {segment}
            </bdi>
          ))
        : "—"}
    </span>
  );
}

export async function download(path: string, filename: string) {
  const response = await apiFetch(path);
  if (!response.ok) throw new Error(`${response.status}`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
