const FOLD: Record<string, string> = { ə: "e", ı: "i", ö: "o", ü: "u", ğ: "g", ç: "c", ş: "s", İ: "i", I: "i" };

/** Same length as the input, so positions found here are valid in the original text. */
export function fold(text: string): string {
  let out = "";
  for (const unit of text.split("")) {
    const lower = unit === "İ" || unit === "I" ? "i" : unit.toLowerCase();
    out += FOLD[lower] ?? (lower.length === 1 ? lower : unit);
  }
  return out;
}

export interface Range {
  start: number;
  end: number;
}

export function findAll(text: string, query: string): Range[] {
  const needle = fold(query.trim());
  if (!needle) return [];
  const haystack = fold(text);
  const found: Range[] = [];
  for (let at = haystack.indexOf(needle); at !== -1; at = haystack.indexOf(needle, at + needle.length)) {
    found.push({ start: at, end: at + needle.length });
  }
  return found;
}
