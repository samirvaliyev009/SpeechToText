import { type ReactNode, type TextareaHTMLAttributes, useMemo } from "react";

export interface Mark {
  start: number;
  end: number;
  kind: "uncertain" | "match" | "current";
}

const STRENGTH = { uncertain: 0, match: 1, current: 2 };

/** Cuts the text into runs; where marks overlap, the stronger kind wins. */
function runs(text: string, marks: Mark[]): ReactNode[] {
  if (!marks.length) return [text];
  const edges = [...new Set([0, text.length, ...marks.flatMap((m) => [m.start, m.end])])].filter((e) => e >= 0 && e <= text.length).sort((a, b) => a - b);
  const sorted = [...marks].sort((a, b) => a.start - b.start);
  const out: ReactNode[] = [];
  let first = 0;
  for (let i = 0; i + 1 < edges.length; i++) {
    const [a, b] = [edges[i], edges[i + 1]];
    while (first < sorted.length && sorted[first].end <= a) first++;
    let kind: Mark["kind"] | null = null;
    for (let j = first; j < sorted.length && sorted[j].start <= a; j++) {
      if (sorted[j].end >= b && (kind === null || STRENGTH[sorted[j].kind] > STRENGTH[kind])) kind = sorted[j].kind;
    }
    const piece = text.slice(a, b);
    out.push(
      kind ? (
        <mark key={a} className={`mark-${kind}`}>
          {piece}
        </mark>
      ) : (
        piece
      ),
    );
  }
  return out;
}

type Props = TextareaHTMLAttributes<HTMLTextAreaElement> & { value: string; marks: Mark[] };

/**
 * A text area that grows with its text and can show marks. The marks are painted by a copy of
 * the text behind the (transparent) text area, which also gives the pair its height.
 */
export function HighlightTextarea({ value, marks, className = "", ...rest }: Props) {
  const content = useMemo(() => runs(value, marks), [value, marks]);
  return (
    <div className={`htext ${className}`}>
      <div className="htext-back" aria-hidden>
        {content}
        {"\u200b"}
      </div>
      <textarea value={value} rows={1} spellCheck={false} lang="az" {...rest} />
    </div>
  );
}
