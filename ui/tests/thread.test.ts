import { describe, expect, it } from "vitest";
import type { ServerMessage } from "../src/api";
import { answerSeconds, formatSeconds, citationsToLinks, toThreadMessages } from "../src/thread";

const question: ServerMessage = { id: 1, position: 1, role: "question", content: "Why?", created_at: "", answer: null };
const answer: ServerMessage = {
  id: 2,
  position: 2,
  role: "answer",
  content: "Because [1].",
  created_at: "",
  answer: { model: "m", keywords: "k", cited: [1], sources: [], details: {} },
};

describe("toThreadMessages", () => {
  it("turns saved messages into user and assistant messages and keeps the answer's details", () => {
    const [q, a] = toThreadMessages([question, answer], null);
    expect(q).toMatchObject({ id: "m1", role: "user" });
    expect(a).toMatchObject({ id: "m2", role: "assistant", status: { type: "complete" } });
    expect(a!.metadata!.custom).toEqual({ answer: answer.answer, messageId: answer.id, rating: null });
  });

  it("adds the question in flight with a running answer", () => {
    const messages = toThreadMessages([], { state: "waiting", question: "Later?" });
    expect(messages.map((m) => m.role)).toEqual(["user", "assistant"]);
    expect(messages[1]!.status).toEqual({ type: "running" });
  });

  it("marks a stopped question as cancelled and a failed one as an error", () => {
    expect(toThreadMessages([], { state: "stopped", question: "q" })[1]!.status).toEqual({ type: "incomplete", reason: "cancelled" });
    const failed = toThreadMessages([], { state: "failed", question: "q", error: "boom", busy: false })[1]!;
    expect(failed.status).toEqual({ type: "incomplete", reason: "error", error: "boom" });
  });
});

describe("citationsToLinks", () => {
  it("turns [n] marks into links to #cite-n", () => {
    expect(citationsToLinks("A [1] b [12].")).toBe("A [1](#cite-1) b [12](#cite-12).");
  });
  it("leaves other brackets alone", () => {
    expect(citationsToLinks("No marks [x] here")).toBe("No marks [x] here");
  });
  it("handles marks that touch", () => {
    expect(citationsToLinks("[2][3]")).toBe("[2](#cite-2)[3](#cite-3)");
  });
});

describe("formatSeconds", () => {
  it("shows seconds under a minute and minutes after", () => {
    expect(formatSeconds(7)).toBe("7 s");
    expect(formatSeconds(65)).toBe("1 min 05 s");
    expect(formatSeconds(120)).toBe("2 min 00 s");
  });
});

describe("answerSeconds", () => {
  it("adds the search and the model time, rounded", () => {
    expect(answerSeconds({ search_seconds: { total: 5.245 }, generation: { seconds_total: 71.756 } })).toBe(77);
  });
  it("is null when the details lack a time", () => {
    expect(answerSeconds({})).toBeNull();
    expect(answerSeconds({ search_seconds: { total: 1 } })).toBeNull();
  });
});
