// What the sources list and the details panel show, worked out from the answer the server saved (story 3.3, 4.2, 7.3).
// Pure functions: the screen only draws what they return.
import type { AnswerInfo } from "./api";

export type Source = {
  number: number;
  kind: "books" | "wiki";
  title: string;
  author: string | null;
  where: string;
  link: string;
  text: string;
  score: number | null;
};

/** The passages given to the model, as the server saved them. Entries without a number or a title are skipped. */
export function allSources(answer: AnswerInfo): Source[] {
  const found: Source[] = [];
  for (const raw of answer.sources) {
    if (typeof raw.number !== "number" || typeof raw.title !== "string") continue;
    found.push({
      number: raw.number,
      kind: raw.kind === "wiki" ? "wiki" : "books",
      title: raw.title,
      author: typeof raw.author === "string" && raw.author ? raw.author : null,
      where: typeof raw.where === "string" ? raw.where : "",
      link: typeof raw.link === "string" ? raw.link : "",
      text: typeof raw.text === "string" ? raw.text : "",
      score: typeof raw.score === "number" ? raw.score : null,
    });
  }
  return found;
}

/** Only the sources the answer cites, in the order of their numbers (story 3.3: "only sources the answer actually uses"). */
export function citedSources(answer: AnswerInfo): Source[] {
  const cited = new Set(answer.cited);
  return allSources(answer)
    .filter((source) => cited.has(source.number))
    .sort((a, b) => a.number - b.number);
}

/** "Water Handbook, Jane Author" or "Water purification". */
export function sourceTitle(source: Source): string {
  return source.author ? `${source.title}, ${source.author}` : source.title;
}

/** The place inside the source: a page or section of a book, or the ZIM file and section of an article. */
export function sourcePlace(source: Source): string {
  return source.where;
}

/** The file name of a book (the library path is no use in a browser). */
export function fileName(path: string): string {
  return path.split("/").filter(Boolean).pop() ?? path;
}

/** The first page of a book passage ("p. 12", "pp. 560-561"), or null for a chapter or section. */
export function firstPage(source: Source): number | null {
  const match = /^pp?\. (\d+)/.exec(source.where);
  return match ? Number(match[1]) : null;
}

/** A PDF book opens through the API, at the page of the passage; other books have no address a browser can open. */
export function bookUrl(source: Source): string | null {
  if (source.kind !== "books" || !/\.pdf$/i.test(source.link) || source.link.startsWith("/")) return null;
  const path = source.link.split("/").map(encodeURIComponent).join("/");
  const page = firstPage(source);
  return `/api/books/${path}${page === null ? "" : `#page=${page}`}`;
}

/** A Wikipedia article opens on the local Kiwix; a book has no link a browser could open. */
export function isOpenable(source: Source): boolean {
  return source.kind === "wiki" && /^https?:\/\//.test(source.link);
}

export type Details = {
  noSearch: boolean;
  keywords: string;
  keywordsNote: string;
  counts: [label: string, value: number][];
  notes: string[];
  searchTimes: [label: string, seconds: number][];
  modelTimes: [label: string, seconds: number][];
  tokens: [label: string, value: number][];
  unknownCitations: number[];
};

const num = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);

function pairs(object: unknown, labels: [key: string, label: string][]): [string, number][] {
  const record = (object ?? {}) as Record<string, unknown>;
  const out: [string, number][] = [];
  for (const [key, label] of labels) {
    const value = num(record[key]);
    if (value !== null) out.push([label, value]);
  }
  return out;
}

/** The numbers of the details panel, in the order they are shown. Missing numbers are left out, never shown as 0. */
export function detailsOf(answer: AnswerInfo): Details {
  const d = answer.details as Record<string, unknown>;
  const generation = (d.generation ?? {}) as Record<string, unknown>;
  const first = num(generation.seconds_to_first_token);
  const total = num(generation.seconds_total);
  const modelTimes: [string, number][] = [];
  if (first !== null) modelTimes.push(["first word after", first]);
  if (total !== null) modelTimes.push(["writing the answer", total]);
  return {
    noSearch: d.no_search === true,
    keywords: answer.keywords,
    keywordsNote: typeof d.keywords_note === "string" ? d.keywords_note : "",
    counts: pairs(d, [
      ["books_candidates", "passages from the books"],
      ["wiki_candidates", "passages from Wikipedia"],
      ["duplicates", "identical passages removed"],
      ["overlaps", "passages skipped (repeat a better one)"],
    ]) as [string, number][],
    notes: Array.isArray(d.notes) ? d.notes.filter((n): n is string => typeof n === "string") : [],
    searchTimes: pairs(d.search_seconds, [
      ["keywords", "keywords"],
      ["books", "search in the books"],
      ["wiki", "search in Wikipedia"],
      ["rerank", "ranking"],
      ["total", "search, total"],
    ]),
    modelTimes,
    tokens: pairs(generation, [
      ["prompt_tokens", "prompt"],
      ["cached_prompt_tokens", "prompt, from the cache"],
      ["completion_tokens", "answer"],
    ]) as [string, number][],
    unknownCitations: Array.isArray(d.unknown_citations) ? d.unknown_citations.filter((n): n is number => typeof n === "number") : [],
  };
}

/** "5.3 s" under a minute (one decimal, as the numbers are small), "1 min 05 s" above. */
export function timeText(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)} min ${String(whole % 60).padStart(2, "0")} s`;
}
