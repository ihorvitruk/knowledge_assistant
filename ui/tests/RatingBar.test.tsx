import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Rating } from "../src/api";
import { AnswerWithSources } from "../src/AnswerFooter";
import { answer } from "./fixtures";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const rating = (over: Partial<Rating> = {}): Rating => ({ value: "down", comment: "page is wrong", created_at: "", updated_at: "", sent_to_trace: true, ...over });
const json = (status: number, body?: unknown) => new Response(body === undefined ? null : JSON.stringify(body), { status });

/** A fake server: every call is recorded as "METHOD /path body"; `routes` give the Response. */
function server(routes: Record<string, () => Response>) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${path}`;
    calls.push(init?.body ? `${key} ${init.body}` : key);
    return Promise.resolve(routes[key]?.() ?? json(404, { detail: `no route ${key}` }));
  });
  return calls;
}

const draw = (initial: Rating | null = null, info = answer()) => render(<AnswerWithSources answer={info} messageId={5} rating={initial}>text</AnswerWithSources>);
const up = () => screen.getByRole("button", { name: "Thumbs up" });
const down = () => screen.getByRole("button", { name: "Thumbs down" });

describe("rating under an answer", () => {
  it("shows no comment box and no state until the answer is rated", () => {
    draw();
    expect(up().getAttribute("aria-pressed")).toBe("false");
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("shows a saved rating and its comment when the chat is opened again", () => {
    draw(rating());
    expect(down().getAttribute("aria-pressed")).toBe("true");
    expect(up().getAttribute("aria-pressed")).toBe("false");
    expect((screen.getByRole("textbox", { name: "Comment on the rating" }) as HTMLTextAreaElement).value).toBe("page is wrong");
  });

  it("saves a thumbs up at once and shows the comment box", async () => {
    const calls = server({ "PUT /api/messages/5/rating": () => json(200, rating({ value: "up", comment: "" })) });
    draw();
    await userEvent.click(up());
    await waitFor(() => expect(up().getAttribute("aria-pressed")).toBe("true"));
    expect(calls).toEqual(['PUT /api/messages/5/rating {"value":"up","comment":""}']);
    expect(screen.getByRole("textbox").getAttribute("placeholder")).toBe("Optional comment");
  });

  it("asks for the three facts of a thumbs-down comment", async () => {
    server({ "PUT /api/messages/5/rating": () => json(200, rating({ comment: "" })) });
    draw();
    await userEvent.click(down());
    expect((await screen.findByRole("textbox")).getAttribute("placeholder")).toMatch(/what was wrong.*right answer.*where/i);
  });

  it("changes the thumb, keeping what was typed", async () => {
    const calls = server({ "PUT /api/messages/5/rating": () => json(200, rating({ value: "up", comment: "page is wrong" })) });
    draw(rating());
    await userEvent.click(up());
    await waitFor(() => expect(up().getAttribute("aria-pressed")).toBe("true"));
    expect(calls).toEqual(['PUT /api/messages/5/rating {"value":"up","comment":"page is wrong"}']);
  });

  it("takes the rating back when the same thumb is pressed again", async () => {
    const calls = server({ "DELETE /api/messages/5/rating": () => json(204) });
    draw(rating());
    await userEvent.click(down());
    await waitFor(() => expect(screen.queryByRole("textbox")).toBeNull());
    expect(calls).toEqual(["DELETE /api/messages/5/rating"]);
    expect(down().getAttribute("aria-pressed")).toBe("false");
  });

  it("saves an edited comment only through its button", async () => {
    const calls = server({ "PUT /api/messages/5/rating": () => json(200, rating({ comment: "page 12, not 3" })) });
    draw(rating());
    const save = screen.getByRole("button", { name: "Save comment" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true); // nothing changed
    const box = screen.getByRole("textbox");
    await userEvent.clear(box);
    await userEvent.type(box, "page 12, not 3");
    expect(calls).toEqual([]);
    await userEvent.click(save);
    await waitFor(() => expect(save.disabled).toBe(true));
    expect(calls).toEqual(['PUT /api/messages/5/rating {"value":"down","comment":"page 12, not 3"}']);
  });

  it("says in words when the server refuses, and keeps the old state", async () => {
    server({ "PUT /api/messages/5/rating": () => json(503, { detail: "the chat store does not work: down" }) });
    draw();
    await userEvent.click(up());
    expect((await screen.findByRole("alert")).textContent).toContain("the chat store does not work");
    expect(up().getAttribute("aria-pressed")).toBe("false");
  });

  it("tells whether the score reached the trace, only for an answer that has a trace", () => {
    const traced = answer({ trace_id: "a".repeat(32) });
    draw(rating({ sent_to_trace: false }), traced);
    expect(screen.getByText(/not sent to the trace/)).toBeTruthy();
    cleanup();
    draw(rating(), traced);
    expect(screen.getByText(/; sent to the trace/)).toBeTruthy();
    cleanup();
    draw(rating({ sent_to_trace: false })); // no trace id: nothing to say about the trace
    expect(screen.getByText("Rated thumbs down")).toBeTruthy();
  });

  it("opens the rating guide, fetched once, as formatted text", async () => {
    const calls = server({ "GET /api/rating-guide": () => new Response("# How to rate an answer\n\n## Thumbs up\n\n- It is right.", { status: 200 }) });
    draw();
    await userEvent.click(screen.getByRole("button", { name: "How to rate" }));
    expect((await screen.findByRole("heading", { name: "How to rate an answer" })).tagName).toBe("H1");
    expect(screen.getByText("It is right.").tagName).toBe("LI");
    expect(calls).toEqual(["GET /api/rating-guide"]);
  });

  it("says so when the guide cannot be loaded", async () => {
    server({ "GET /api/rating-guide": () => json(404, { detail: "the rating guide docs/rating-guide.md does not exist" }) });
    draw();
    await userEvent.click(screen.getByRole("button", { name: "How to rate" }));
    expect((await screen.findByRole("alert")).textContent).toContain("does not exist");
  });

  it("draws no rating for an answer whose message id is unknown", () => {
    render(<AnswerWithSources answer={answer()}>text</AnswerWithSources>);
    expect(screen.queryByRole("button", { name: "Thumbs up" })).toBeNull();
  });
});
