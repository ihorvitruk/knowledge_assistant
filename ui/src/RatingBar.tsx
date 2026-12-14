import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import * as api from "./api";
import type { Rating } from "./api";

const HINT = "What was wrong, what the right answer is, and where it is (book and page, or article). See the guide.";

/**
 * Thumbs up and down under an answer, with a comment (story 5.1), and the guide of when to use which (story 5.3).
 * A click saves the rating at once; the same thumb again takes it back; the comment is saved with its own button.
 * `hasTrace` says the answer has a Langfuse trace, so we can tell whether the score reached it (story 7.3).
 */
export function RatingBar({ messageId, initial, hasTrace }: { messageId: number; initial: Rating | null; hasTrace: boolean }) {
  const [rating, setRating] = useState<Rating | null>(initial);
  const [draft, setDraft] = useState(initial?.comment ?? "");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  };

  const press = (value: Rating["value"]) =>
    run(async () => {
      if (rating?.value === value) {
        await api.removeRating(messageId);
        setRating(null);
        setDraft("");
      } else {
        setRating(await api.rateAnswer(messageId, value, draft));
      }
    });

  const saveComment = () =>
    run(async () => {
      if (rating) setRating(await api.rateAnswer(messageId, rating.value, draft));
    });

  const thumb = (value: Rating["value"], symbol: string, label: string) => (
    <button className="thumb" aria-pressed={rating?.value === value} aria-label={label} title={label} disabled={busy} onClick={() => press(value)}>
      {symbol}
    </button>
  );

  return (
    <div className="rating">
      <div className="rating-line">
        <span className="rating-label">Rate this answer</span>
        {thumb("up", "👍", "Thumbs up")}
        {thumb("down", "👎", "Thumbs down")}
        <button className="footer-toggle" aria-expanded={guideOpen} onClick={() => setGuideOpen(!guideOpen)}>
          How to rate
        </button>
        {rating && <span className="rating-state">{stateText(rating, hasTrace)}</span>}
      </div>
      {rating && (
        <div className="rating-comment">
          <textarea aria-label="Comment on the rating" rows={2} value={draft} placeholder={rating.value === "down" ? HINT : "Optional comment"} onChange={(e) => setDraft(e.target.value)} />
          <button className="footer-toggle" disabled={busy || draft.trim() === rating.comment} onClick={saveComment}>
            Save comment
          </button>
        </div>
      )}
      {problem && (
        <p className="rating-problem" role="alert">
          {problem}
        </p>
      )}
      {guideOpen && <Guide />}
    </div>
  );
}

function stateText(rating: Rating, hasTrace: boolean): string {
  const base = rating.value === "up" ? "Rated thumbs up" : "Rated thumbs down";
  if (!hasTrace) return base;
  return rating.sent_to_trace ? `${base}; sent to the trace` : `${base}; not sent to the trace (Langfuse is off or did not answer)`;
}

/** The guide of story 5.3: fetched when it is first opened, shown as Markdown. */
function Guide() {
  const [text, setText] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    let current = true;
    api.ratingGuide().then(
      (guide) => current && setText(guide),
      (error) => current && setProblem(error instanceof Error ? error.message : String(error)),
    );
    return () => {
      current = false;
    };
  }, []);
  return (
    <div className="guide" aria-label="Rating guide">
      {problem ? <p role="alert">{problem}</p> : text === null ? <p>Loading the guide…</p> : <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>}
    </div>
  );
}
