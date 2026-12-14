// What the thread shows. The server's messages are the truth; on top of them the screen keeps at most one
// "turn in flight": a question that has been sent and is waiting, or has been stopped, or has failed.
// A stopped or failed question is saved nowhere (ADR 0008, step 17), so it lives here only until the next action.
import type { ThreadMessageLike } from "@assistant-ui/react";
import type { ServerMessage } from "./api";

export type Turn =
  | { state: "waiting"; question: string }
  | { state: "stopped"; question: string }
  | { state: "failed"; question: string; error: string; busy: boolean };

export type AnswerMeta = { model: string; cited: number[]; sources: unknown[] };

export function toThreadMessages(saved: readonly ServerMessage[], turn: Turn | null): ThreadMessageLike[] {
  const messages: ThreadMessageLike[] = saved.map((m) =>
    m.role === "question"
      ? { id: `m${m.id}`, role: "user", content: [{ type: "text", text: m.content }] }
      : {
          id: `m${m.id}`,
          role: "assistant",
          content: [{ type: "text", text: m.content }],
          status: { type: "complete", reason: "stop" },
          metadata: { custom: { answer: m.answer, messageId: m.id, rating: m.rating ?? null } },
        },
  );
  if (turn) {
    messages.push({ id: "turn-question", role: "user", content: [{ type: "text", text: turn.question }] });
    messages.push({ id: "turn-answer", role: "assistant", content: [], status: statusOf(turn) });
  }
  return messages;
}

function statusOf(turn: Turn): NonNullable<ThreadMessageLike["status"]> {
  if (turn.state === "waiting") return { type: "running" };
  if (turn.state === "stopped") return { type: "incomplete", reason: "cancelled" };
  return { type: "incomplete", reason: "error", error: turn.error };
}

/** Turn each `[n]` mark into a Markdown link `[n](#cite-n)`, so the Markdown renderer hands it to us to draw as a badge. */
export function citationsToLinks(text: string): string {
  return text.replace(/\[(\d+)\]/g, "[$1](#cite-$1)");
}

/** "1 min 05 s" for the working indicator. */
export function formatSeconds(seconds: number): string {
  if (seconds < 60) return `${seconds} s`;
  return `${Math.floor(seconds / 60)} min ${String(seconds % 60).padStart(2, "0")} s`;
}

/** Whole seconds an answer took (search + model), from its saved details; null if the details lack them. */
export function answerSeconds(details: Record<string, unknown>): number | null {
  const search = (details.search_seconds as { total?: number } | undefined)?.total;
  const model = (details.generation as { seconds_total?: number } | undefined)?.seconds_total;
  if (typeof search !== "number" || typeof model !== "number") return null;
  return Math.round(search + model);
}
