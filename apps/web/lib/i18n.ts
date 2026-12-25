export type Locale = "fa" | "en";

export const LOCALES: Record<Locale, { dir: "rtl" | "ltr"; label: string }> = {
  fa: { dir: "rtl", label: "فارسی" },
  en: { dir: "ltr", label: "English" },
};

const fa = {
  productName: "پلاک‌خوان سازمانی",
  productTagline: "سامانه‌ی تشخیص خودکار پلاک",
  systemStatus: "وضعیت سامانه",
  systemStatusHint: "وضعیت زنده‌ی سرویس‌های زیرساخت، هر ۱۰ ثانیه به‌روز می‌شود.",
  overall: "وضعیت کلی",
  ready: "آماده",
  degraded: "کارکرد محدود",
  not_ready: "خارج از سرویس",
  unreachable: "API در دسترس نیست",
  checking: "در حال بررسی…",
  ok: "سالم",
  error: "خطا",
  skipped: "غیرفعال",
  critical: "حیاتی",
  optional: "غیرحیاتی",
  latency: "تأخیر",
  ms: "میلی‌ثانیه",
  lastChecked: "آخرین بررسی",
  refresh: "بررسی دوباره",
  version: "نسخه",
  environment: "محیط",
  checks: {
    database: "پایگاه داده (PostgreSQL)",
    schema: "مهاجرت‌های پایگاه داده",
    redis: "Redis",
    worker: "پردازشگر پس‌زمینه (Celery)",
  } as Record<string, string>,
  theme: { light: "روشن", dark: "تیره", toggle: "تغییر پوسته" },
  language: "زبان",
};

const en: typeof fa = {
  productName: "Plate Recognition Enterprise",
  productTagline: "Automatic number plate recognition",
  systemStatus: "System status",
  systemStatusHint: "Live state of the infrastructure services, refreshed every 10 seconds.",
  overall: "Overall",
  ready: "Ready",
  degraded: "Degraded",
  not_ready: "Not ready",
  unreachable: "API unreachable",
  checking: "Checking…",
  ok: "Healthy",
  error: "Error",
  skipped: "Disabled",
  critical: "Critical",
  optional: "Non-critical",
  latency: "Latency",
  ms: "ms",
  lastChecked: "Last checked",
  refresh: "Check again",
  version: "Version",
  environment: "Environment",
  checks: {
    database: "Database (PostgreSQL)",
    schema: "Database migrations",
    redis: "Redis",
    worker: "Background worker (Celery)",
  },
  theme: { light: "Light", dark: "Dark", toggle: "Toggle theme" },
  language: "Language",
};

export const dictionaries: Record<Locale, typeof fa> = { fa, en };
export type Dictionary = typeof fa;
