export interface Piece { kind: "same" | "added" | "removed"; text: string }

const words = (s: string) => s.match(/\S+\s*|\s+/g) ?? [];

/** What changed between two texts, word by word (a prompt is made of paragraphs: whole lines would say little). */
export function textDiff(before: string, after: string): Piece[] {
  const a = words(before);
  const b = words(after);
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let end = 0;
  while (end < a.length - start && end < b.length - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end++;
  const x = a.slice(start, a.length - end);
  const y = b.slice(start, b.length - end);
  // Longest common subsequence of the middle part.
  const w = y.length + 1;
  const len = new Uint16Array((x.length + 1) * w);
  for (let i = x.length - 1; i >= 0; i--) {
    for (let j = y.length - 1; j >= 0; j--) {
      len[i * w + j] = x[i] === y[j] ? len[(i + 1) * w + j + 1] + 1 : Math.max(len[(i + 1) * w + j], len[i * w + j + 1]);
    }
  }
  const out: Piece[] = [];
  const add = (kind: Piece["kind"], text: string) => {
    const last = out[out.length - 1];
    if (last?.kind === kind) last.text += text; else if (text) out.push({ kind, text });
  };
  add("same", a.slice(0, start).join(""));
  let i = 0;
  let j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { add("same", x[i]); i++; j++; }
    else if (i < x.length && (j >= y.length || len[(i + 1) * w + j] >= len[i * w + j + 1])) add("removed", x[i++]);
    else add("added", y[j++]);
  }
  add("same", a.slice(a.length - end).join(""));
  return out;
}

/** A long unchanged part shortened to what surrounds the changes. */
export function shorten(text: string, first: boolean, last: boolean, keep = 160): string {
  if (text.length <= keep * 2 + 40) return text;
  const head = first ? "" : text.slice(0, keep);
  const tail = last ? "" : text.slice(-keep);
  return `${head}\n[…]\n${tail}`;
}
