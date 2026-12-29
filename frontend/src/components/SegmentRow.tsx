import { Check, Undo2 } from "lucide-react";
import { memo, useMemo } from "react";
import type { Segment } from "../lib/api";
import { clock } from "../lib/format";
import type { Range } from "../lib/text";
import { HighlightTextarea, type Mark } from "./HighlightTextarea";
import { IconButton } from "./ui";

/** Finds the words that the model was unsure about in the (possibly edited) text. */
export function uncertainWords(segment: Segment, threshold: number): Mark[] {
  if (segment.reviewed || segment.confidence === "unclear" || !segment.words) return [];
  const marks: Mark[] = [];
  let from = 0;
  for (const [word, , , probability] of segment.words) {
    const at = segment.text.indexOf(word, from);
    if (at === -1) continue;
    from = at + word.length;
    if (probability < threshold) {
      const trimmed = word.replace(/[.,!?;:…"»”]+$/, "");
      marks.push({ start: at, end: at + (trimmed.length || word.length), kind: "uncertain" });
    }
  }
  return marks;
}

interface Props {
  segment: Segment;
  threshold: number;
  active: boolean;
  matches: Range[] | undefined;
  /** Index of the selected search result inside this line, or -1. */
  currentMatch: number;
  readOnly: boolean;
  showLanguage: boolean;
  onSeek: (seconds: number) => void;
  onChange: (id: number, change: { text?: string; reviewed?: boolean }) => void;
}

const LANGUAGE_NAMES: Record<string, string> = { az: "AZ", ru: "RU", tr: "TR", en: "EN" };

export const SegmentRow = memo(function SegmentRow({ segment, threshold, active, matches, currentMatch, readOnly, showLanguage, onSeek, onChange }: Props) {
  const doubts = useMemo(() => uncertainWords(segment, threshold), [segment, threshold]);
  const marks = useMemo<Mark[]>(
    () => [
      ...doubts,
      ...(matches ?? []).map((m, i) => ({ ...m, kind: i === currentMatch ? ("current" as const) : ("match" as const) })),
    ],
    [doubts, matches, currentMatch],
  );
  const doubtful = segment.confidence !== "ok" && !segment.reviewed && !segment.edited;
  return (
    <li id={`seg-${segment.id}`} className={`segment ${active ? "active" : ""} ${doubtful ? `is-${segment.confidence}` : ""}`} aria-current={active || undefined}>
      <button type="button" className="stamp" onClick={() => onSeek(segment.start)} title={`${clock(segment.start)} – ${clock(segment.end)}: bu yerə keç`}>
        {clock(segment.start)}
      </button>
      <div className="segment-main">
        <HighlightTextarea
          value={segment.text}
          marks={marks}
          readOnly={readOnly}
          aria-label={`${clock(segment.start)} mətni`}
          placeholder="Bu hissənin mətni silinib"
          onClick={() => !active && onSeek(segment.start)}
          onChange={(e) => onChange(segment.id, { text: e.target.value })}
        />
        {segment.confidence === "unclear" && !segment.edited && !segment.reviewed && (
          <p className="unclear-note">
            {segment.guess ? (
              <>
                Nitq aydın deyil. Modelin təxmini: «{segment.guess}»
                {!readOnly && (
                  <button type="button" className="link-btn" onClick={() => onChange(segment.id, { text: segment.guess! })}>
                    Təxmini mətnə yaz
                  </button>
                )}
              </>
            ) : (
              "Burada danışıq eşidilir, amma sözləri tanımaq mümkün olmadı. Dinləyib özünüz yaza bilərsiniz."
            )}
          </p>
        )}
      </div>
      <div className="segment-side">
        {showLanguage && segment.language && <span className="lang-tag">{LANGUAGE_NAMES[segment.language] ?? segment.language}</span>}
        {!readOnly && segment.edited && (
          <IconButton label="Tanınmış mətnə qaytar" onClick={() => onChange(segment.id, { text: segment.original_text })}>
            <Undo2 aria-hidden />
          </IconButton>
        )}
        {!readOnly && (segment.reviewed || doubts.length > 0 || (segment.confidence !== "ok" && !segment.edited)) && (
          <IconButton
            label={segment.reviewed ? "Yoxlanılıb. İşarəni götür" : "Yoxladım, düzgündür"}
            className={segment.reviewed ? "reviewed" : ""}
            aria-pressed={segment.reviewed}
            onClick={() => onChange(segment.id, { reviewed: !segment.reviewed })}
          >
            <Check aria-hidden />
          </IconButton>
        )}
      </div>
    </li>
  );
});
