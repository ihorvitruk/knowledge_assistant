import { describe, expect, it } from "vitest";
import { allSources, citedSources, detailsOf, bookUrl, fileName, firstPage, isOpenable, sourceTitle, timeText, type Source } from "../src/sources";
import { answer } from "./fixtures";

describe("sources", () => {
  it("lists only the cited sources, by number", () => {
    expect(citedSources(answer()).map((s) => s.number)).toEqual([1, 3]);
    expect(allSources(answer())).toHaveLength(3);
  });

  it("skips a saved source that has no number or title instead of failing", () => {
    expect(allSources(answer({ sources: [{ title: "x" }, { number: 1 }, { number: 2, title: "ok" }] })).map((s) => s.number)).toEqual([2]);
  });

  it("names a book with its author and an article by its title", () => {
    const [book, article] = allSources(answer()) as [Source, Source];
    expect(sourceTitle(book)).toBe("Water Handbook, Jane Author");
    expect(sourceTitle(article)).toBe("Water");
  });

  it("opens an article on Kiwix, but not a book file", () => {
    const [book, article] = allSources(answer()) as [Source, Source];
    expect([isOpenable(book), isOpenable(article)]).toEqual([false, true]);
    expect(fileName(book.link)).toBe("water.pdf");
  });
});

describe("bookUrl", () => {
  const [book] = allSources(answer()) as [Source];
  it("opens a PDF through the API at the first page of the passage", () => {
    expect(bookUrl({ ...book, link: "My Book (2009).pdf", where: "pp. 560-561" })).toBe("/api/books/My%20Book%20(2009).pdf#page=560");
    expect(firstPage({ ...book, where: "p. 12" })).toBe(12);
  });
  it("opens a book without a page number at its start, and encodes folders one by one", () => {
    expect(bookUrl({ ...book, link: "a b/c.pdf", where: "section: Intro" })).toBe("/api/books/a%20b/c.pdf");
  });
  it("has no address for other formats, articles, or absolute paths", () => {
    expect(bookUrl({ ...book, link: "x.epub" })).toBeNull();
    expect(bookUrl({ ...book, kind: "wiki", link: "x.pdf" })).toBeNull();
    expect(bookUrl({ ...book, link: "/etc/x.pdf" })).toBeNull();
  });
});

describe("detailsOf", () => {
  it("collects the keywords, counts, times and tokens in the order they are shown", () => {
    const d = detailsOf(answer());
    expect(d.keywords).toBe("boil water");
    expect(d.counts.map(([label]) => label)[0]).toBe("passages from the books");
    expect(d.searchTimes.at(-1)).toEqual(["search, total", 7.2]);
    expect(d.modelTimes).toEqual([["first word after", 5.1], ["writing the answer", 15]]);
    expect(d.tokens[0]).toEqual(["prompt", 3140]);
    expect(d.noSearch).toBe(false);
  });

  it("leaves out a number the details do not have, instead of showing 0", () => {
    const d = detailsOf(answer({ details: { generation: { completion_tokens: 10 } } }));
    expect(d.tokens).toEqual([["answer", 10]]);
    expect(d.searchTimes).toEqual([]);
    expect(d.counts).toEqual([]);
  });

  it("knows an answer made without a search", () => {
    expect(detailsOf(answer({ keywords: "", cited: [], sources: [], details: { no_search: true } })).noSearch).toBe(true);
  });
});

describe("timeText", () => {
  it("shows seconds with one decimal, then minutes", () => {
    expect(timeText(5.123)).toBe("5.1 s");
    expect(timeText(65.4)).toBe("1 min 05 s");
  });
});
