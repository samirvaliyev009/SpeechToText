import { ChevronDown, Download } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { downloadExport, type ExportFormat, exportUrl } from "../lib/api";
import { useApp } from "../lib/app";
import { FORMATS } from "../lib/format";
import { useFeedback } from "./ui";

/** Button for the default format plus a menu with all formats and options. */
export function ExportMenu({ id, before, compact, hasUncertain = true }: { id: string; before?: () => Promise<unknown>; compact?: boolean; hasUncertain?: boolean }) {
  const { settings } = useApp();
  const { fail, toast } = useFeedback();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [timestamps, setTimestamps] = useState(settings.export_timestamps);
  const [mark, setMark] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !box.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const run = async (format: ExportFormat) => {
    setOpen(false);
    setBusy(true);
    try {
      await before?.();
      const name = await downloadExport(exportUrl(id, format, timestamps, mark));
      toast(`Yükləndi: ${name}`);
    } catch (error) {
      fail(error);
    } finally {
      setBusy(false);
    }
  };

  const main = settings.export_format;
  return (
    <div className="split" ref={box}>
      <button type="button" className={`btn btn-${compact ? "ghost btn-small" : "secondary btn-normal"}`} disabled={busy} onClick={() => run(main)} title={`${FORMATS[main].label} kimi yüklə`}>
        <Download aria-hidden />
        {FORMATS[main].label}
      </button>
      <button
        type="button"
        className={`btn btn-${compact ? "ghost btn-small" : "secondary btn-normal"} split-more`}
        aria-label="Başqa formatda yüklə"
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={busy}
        onClick={() => setOpen(!open)}
      >
        <ChevronDown aria-hidden />
      </button>
      {open && (
        <div className="menu" role="menu" aria-label="Yükləmə formatı">
          {(Object.keys(FORMATS) as ExportFormat[]).map((format) => (
            <button key={format} type="button" role="menuitem" onClick={() => run(format)}>
              <strong>{FORMATS[format].label}</strong>
              <span>{FORMATS[format].hint}</span>
            </button>
          ))}
          <div className="menu-options">
            <label>
              <input type="checkbox" checked={timestamps} onChange={(e) => setTimestamps(e.target.checked)} />
              TXT, DOCX və PDF-də vaxt kodları
            </label>
            {hasUncertain && (
              <label>
                <input type="checkbox" checked={mark} onChange={(e) => setMark(e.target.checked)} />
                Qeyri-müəyyən yerləri [?] ilə göstər
              </label>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
