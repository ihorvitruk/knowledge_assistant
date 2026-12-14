import type { AnswerInfo } from "../src/api";

export const answer = (over: Partial<AnswerInfo> = {}): AnswerInfo => ({
  model: "ornith:35b",
  keywords: "boil water",
  cited: [3, 1],
  sources: [
    { number: 1, kind: "books", title: "Water Handbook", author: "Jane Author", where: "p. 12", link: "library/books/water.pdf", text: "Boil it.", score: 0.91 },
    { number: 2, kind: "wiki", title: "Water", author: null, where: "Wikipedia > Safety", link: "http://localhost:8080/content/w/Water", text: "Water boils.", score: 0.5 },
    { number: 3, kind: "wiki", title: "Boiling", author: null, where: "Wikipedia", link: "http://localhost:8080/content/w/Boiling", text: "Boiling is.", score: 0.4 },
  ],
  details: {
    keywords_note: "made by ornith:35b in 0.5 s",
    books_candidates: 30,
    wiki_candidates: 12,
    duplicates: 2,
    overlaps: 0,
    notes: [],
    search_seconds: { keywords: 0.5, books: 0.4, wiki: 4.3, rerank: 2, total: 7.2 },
    unknown_citations: [],
    generation: { prompt_tokens: 3140, cached_prompt_tokens: 0, completion_tokens: 396, seconds_to_first_token: 5.1, seconds_total: 15 },
  },
  trace_id: null,
  trace_url: null,
  ...over,
});
