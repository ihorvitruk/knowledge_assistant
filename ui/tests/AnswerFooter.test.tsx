import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup } from "@testing-library/react";
import { AnswerWithSources, providerNote } from "../src/AnswerFooter";
import { AnswerText } from "../src/AnswerText";
import { answer } from "./fixtures";

afterEach(cleanup);

const draw = (info = answer(), text = "Boil it [1]. Water boils [2]. Then cool it [3].") =>
  render(
    <AnswerWithSources answer={info}>
      <AnswerText text={text} />
    </AnswerWithSources>,
  );

describe("sources under an answer", () => {
  it("lists nothing until Sources is pressed, then the cited sources with title, author and place", async () => {
    draw();
    expect(screen.queryByRole("list", { name: "Sources" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Sources (2)" }));
    const list = screen.getByRole("list", { name: "Sources" });
    const cards = within(list).getAllByRole("listitem") as [HTMLElement, HTMLElement];
    expect(cards).toHaveLength(2); // [2] is not cited by the saved answer, so it is not listed
    expect(cards[0].textContent).toContain("Water Handbook, Jane Author");
    expect(cards[0].textContent).toContain("p. 12");
    expect(cards[1].textContent).toContain("Boiling");
  });

  it("makes a cited [n] a button that opens the list and shows the whole passage", async () => {
    draw();
    await userEvent.click(screen.getByRole("button", { name: "Show source 3" }));
    const card = document.getElementById("source-3")!;
    expect(card.querySelector("blockquote")?.textContent).toBe("Boiling is.");
    expect(within(card).getByRole("link", { name: /Kiwix/ }).getAttribute("href")).toBe("http://localhost:8080/content/w/Boiling");
    expect(document.getElementById("source-1")?.querySelector("blockquote")).toBeNull(); // the other card stays closed
  });

  it("links a PDF book at the page of the passage", async () => {
    draw(answer({ sources: [{ number: 1, kind: "books", title: "Water Handbook", author: "Jane Author", where: "pp. 12-13", link: "water.pdf", text: "Boil it.", score: 0.9 }] }));
    await userEvent.click(screen.getByRole("button", { name: "Show source 1" }));
    const link = within(document.getElementById("source-1")!).getByRole("link");
    expect(link.getAttribute("href")).toBe("/api/books/water.pdf#page=12");
    expect(link.textContent).toContain("page 12");
  });

  it("shows only the file name of a book that cannot be opened", async () => {
    draw(answer({ sources: [{ number: 1, kind: "books", title: "T", author: null, where: "section: A", link: "x.epub", text: "t", score: 0.9 }] }));
    await userEvent.click(screen.getByRole("button", { name: "Show source 1" }));
    const card = document.getElementById("source-1")!;
    expect(card.textContent).toContain("File: x.epub");
    expect(within(card).queryByRole("link")).toBeNull();
  });

  it("leaves a mark that the answer does not cite as plain text", () => {
    draw();
    expect(screen.queryByRole("button", { name: "Show source 2" })).toBeNull();
    expect(document.querySelector('.cite[data-source="2"]')?.tagName).toBe("SPAN");
  });

  it("opens and closes a passage from the list itself", async () => {
    draw();
    await userEvent.click(screen.getByRole("button", { name: "Sources (2)" }));
    const head = within(document.getElementById("source-1")!).getByRole("button", { expanded: false });
    await userEvent.click(head);
    expect(document.getElementById("source-1")?.querySelector("blockquote")?.textContent).toBe("Boil it.");
    await userEvent.click(head);
    expect(document.getElementById("source-1")?.querySelector("blockquote")).toBeNull();
  });

  it("has no Sources button when the answer cites nothing, but still has Details", () => {
    draw(answer({ cited: [] }), "I could not find it.");
    expect(screen.queryByRole("button", { name: /Sources/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Details" })).toBeTruthy();
  });
});

describe("details panel", () => {
  it("shows keywords, counts, passages with scores, times and tokens", async () => {
    draw();
    await userEvent.click(screen.getByRole("button", { name: "Details" }));
    const panel = screen.getByLabelText("Details of this answer");
    expect(panel.textContent).toContain("boil water");
    expect(panel.textContent).toContain("passages from the books 30");
    expect(panel.textContent).toContain("search, total 7.2 s");
    expect(panel.textContent).toContain("prompt 3,140");
    const rows = within(panel).getAllByRole("row") as HTMLElement[];
    expect(rows).toHaveLength(4); // header + the 3 passages given to the model, cited or not
    expect(rows[2]!.textContent).toContain("0.500");
    expect(rows[1]!.textContent).toContain("yes");
    expect(rows[2]!.textContent).not.toContain("yes");
  });

  it("links to the trace when there is one, and says why not when there is none", async () => {
    const { unmount } = draw(answer({ trace_id: "abc", trace_url: "http://localhost:3000/trace/abc" }));
    await userEvent.click(screen.getByRole("button", { name: "Details" }));
    expect(screen.getByRole("link", { name: "Open the trace in Langfuse" }).getAttribute("href")).toBe("http://localhost:3000/trace/abc");
    unmount();
    draw();
    await userEvent.click(screen.getByRole("button", { name: "Details" }));
    expect(screen.getByText(/tracing was off/)).toBeTruthy();
  });

  it("says an answer from the model alone had no search", async () => {
    draw(answer({ keywords: "", cited: [], sources: [], details: { no_search: true } }), "From memory.");
    await userEvent.click(screen.getByRole("button", { name: "Details" }));
    expect(screen.getByText(/the model alone/)).toBeTruthy();
    expect(screen.queryByText("Passages given to the model")).toBeNull();
  });
});

describe("providerNote", () => {
  const withProvider = (provider?: unknown) => ({ ...answer(), details: provider === undefined ? {} : { provider } });
  it("names the provider and marks an online one", () => {
    expect(providerNote(withProvider("gemini"))).toBe(" (Google AI Studio, online)");
    expect(providerNote(withProvider("ollama"))).toBe(" (Ollama)");
  });
  it("says nothing for an answer saved before the provider was recorded", () => {
    expect(providerNote(withProvider())).toBe("");
  });
});
