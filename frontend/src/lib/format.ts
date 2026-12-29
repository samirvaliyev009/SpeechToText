import type { ExportFormat, Language, Status } from "./api";

const pad = (n: number) => String(Math.floor(n)).padStart(2, "0");

/** 1:02:05 or 02:05 */
export function clock(seconds: number, forceHours = false): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const rest = `${pad((s % 3600) / 60)}:${pad(s % 60)}`;
  return h > 0 || forceHours ? `${h}:${rest}` : rest;
}

/** "1 saat 12 dəq", "4 dəq 10 san", "8 san" */
export function duration(seconds: number): string {
  const s = Math.round(seconds);
  if (s < 60) return `${s} san`;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h > 0) return m ? `${h} saat ${m} dəq` : `${h} saat`;
  return s % 60 && m < 10 ? `${m} dəq ${s % 60} san` : `${m} dəq`;
}

/** Rough wording for estimates: never more exact than it can be. */
export function about(seconds: number): string {
  if (seconds < 50) return "1 dəqiqədən az";
  const minutes = seconds / 60;
  if (minutes < 60) return `təxminən ${Math.round(minutes)} dəq`;
  const hours = Math.floor(minutes / 60);
  const rest = Math.round((minutes % 60) / 5) * 5;
  if (rest === 60) return `təxminən ${hours + 1} saat`;
  return rest ? `təxminən ${hours} saat ${rest} dəq` : `təxminən ${hours} saat`;
}

export function decimal(value: number, digits = 1): string {
  return value.toFixed(digits).replace(".", ",");
}

export function bytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 ** 2) return `${Math.round(size / 1024)} KB`;
  if (size < 1024 ** 3) return `${decimal(size / 1024 ** 2)} MB`;
  return `${decimal(size / 1024 ** 3, 2)} GB`;
}

/** 12 345 */
export function integer(value: number): string {
  return Math.round(value)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");
}

export function dateTime(iso: string): string {
  const d = new Date(iso);
  return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

const MONTHS = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avq", "sen", "okt", "noy", "dek"];

/** "2026-12-29" → "29 dek" */
export function shortDay(isoDay: string): string {
  const [, month, day] = isoDay.split("-").map(Number);
  return `${day} ${MONTHS[month - 1]}`;
}

export const STATUS: Record<Status, string> = {
  preparing: "Hazırlanır",
  ready: "Başlanmayıb",
  queued: "Növbədə",
  processing: "Emal olunur",
  done: "Hazırdır",
  failed: "Alınmadı",
  cancelled: "Dayandırılıb",
};

export const LANGUAGES: Record<Language, string> = {
  az: "Azərbaycan dili",
  auto: "Avtomatik təyin et",
  "az+ru": "Qarışıq: Azərbaycan və rus",
  ru: "Rus dili",
  tr: "Türk dili",
  en: "İngilis dili",
};

export function languageName(code: string | null): string {
  if (!code) return "—";
  if (code.includes("+")) return code.split("+").map((c) => LANGUAGES[c as Language]?.replace(" dili", "") ?? c).join(" və ");
  return LANGUAGES[code as Language] ?? code;
}

export const FORMATS: Record<ExportFormat, { label: string; hint: string }> = {
  docx: { label: "DOCX", hint: "Word sənədi" },
  pdf: { label: "PDF", hint: "Çap üçün sənəd" },
  txt: { label: "TXT", hint: "Sadə mətn" },
  srt: { label: "SRT", hint: "Altyazı, vaxt kodları ilə" },
  vtt: { label: "VTT", hint: "Veb altyazı, vaxt kodları ilə" },
  json: { label: "JSON", hint: "Bütün məlumatlar" },
};
