import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { AnswerInfo, Rating } from "./api";
import { RatingBar } from "./RatingBar";
import { allSources, bookUrl, citedSources, detailsOf, fileName, firstPage, isOpenable, sourcePlace, sourceTitle, timeText, type Source } from "./sources";
import { answerSeconds, formatSeconds } from "./thread";

/** What a `[n]` mark in the text needs from the answer it sits in: which numbers have a source, and how to open one. */
type CitationLinks = { cited: ReadonlySet<number>; open: (number: number) => void };
const CitationContext = createContext<CitationLinks | null>(null);
export const useCitations = () => useContext(CitationContext);

/**
 * One answer's text and what hangs under it. It owns the state both share: a click on `[n]` in the text opens the
 * sources list at that source and shows its passage; the footer draws the list and the details panel (step 19).
 */
export function AnswerWithSources({
  answer,
  messageId,
  rating = null,
  children,
}: {
  answer: AnswerInfo | null | undefined;
  messageId?: number;
  rating?: Rating | null;
  children: ReactNode;
}) {
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [shown, setShown] = useState<ReadonlySet<number>>(new Set());
  const [pointed, setPointed] = useState<{ number: number; times: number } | null>(null);

  const open = useCallback((number: number) => {
    setSourcesOpen(true);
    setShown((before) => new Set(before).add(number));
    setPointed((before) => ({ number, times: (before?.times ?? 0) + 1 }));
  }, []);
  const links: CitationLinks | null = answer ? { cited: new Set(citedSources(answer).map((s) => s.number)), open } : null;

  return (
    <CitationContext.Provider value={links}>
      {children}
      {answer && (
        <AnswerFooter
          answer={answer}
          messageId={messageId}
          rating={rating}
          sourcesOpen={sourcesOpen}
          setSourcesOpen={setSourcesOpen}
          shown={shown}
          toggleShown={(number) =>
            setShown((before) => {
              const next = new Set(before);
              if (!next.delete(number)) next.add(number);
              return next;
            })
          }
          pointed={pointed}
        />
      )}
    </CitationContext.Provider>
  );
}

type FooterProps = {
  answer: AnswerInfo;
  messageId?: number;
  rating: Rating | null;
  sourcesOpen: boolean;
  setSourcesOpen: (open: boolean) => void;
  shown: ReadonlySet<number>;
  toggleShown: (number: number) => void;
  pointed: { number: number; times: number } | null;
};

/** ` (Google AI Studio, online)` or ` (Ollama)`: the provider an answer came from, as the server saved it in the details. Nothing for answers saved before step 24. */
export function providerNote(answer: AnswerInfo): string {
  const name = answer.details?.provider;
  if (typeof name !== "string") return "";
  const label = PROVIDER_NAMES[name] ?? name;
  return ` (${label}${name === "gemini" ? ", online" : ""})`;
}
const PROVIDER_NAMES: Record<string, string> = { ollama: "Ollama", gemini: "Google AI Studio" };

/** Under each answer: the model and the time, the sources it cites, the details panel, and the rating (step 20). */
export function AnswerFooter({ answer, messageId, rating, sourcesOpen, setSourcesOpen, shown, toggleShown, pointed }: FooterProps) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const seconds = answerSeconds(answer.details);
  const sources = citedSources(answer);
  return (
    <div className="answer-footer">
      <div className="footer-line">
        <span>
          Answered by {answer.model}
          {providerNote(answer)}
          {seconds !== null && ` in ${formatSeconds(seconds)}`}
        </span>
        {sources.length > 0 && (
          <button className="footer-toggle" aria-expanded={sourcesOpen} onClick={() => setSourcesOpen(!sourcesOpen)}>
            Sources ({sources.length})
          </button>
        )}
        <button className="footer-toggle" aria-expanded={detailsOpen} onClick={() => setDetailsOpen(!detailsOpen)}>
          Details
        </button>
      </div>
      {messageId !== undefined && <RatingBar messageId={messageId} initial={rating} hasTrace={Boolean(answer.trace_id)} />}
      {sourcesOpen && <SourceList sources={sources} shown={shown} toggleShown={toggleShown} pointed={pointed} />}
      {detailsOpen && <DetailsPanel answer={answer} />}
    </div>
  );
}

function SourceList({ sources, shown, toggleShown, pointed }: { sources: Source[]; shown: ReadonlySet<number>; toggleShown: (n: number) => void; pointed: FooterProps["pointed"] }) {
  return (
    <ol className="sources" aria-label="Sources">
      {sources.map((source) => (
        <SourceCard key={source.number} source={source} expanded={shown.has(source.number)} toggle={() => toggleShown(source.number)} pointed={pointed?.number === source.number ? pointed.times : 0} />
      ))}
    </ol>
  );
}

function SourceCard({ source, expanded, toggle, pointed }: { source: Source; expanded: boolean; toggle: () => void; pointed: number }) {
  const card = useRef<HTMLLIElement>(null);
  const [flash, setFlash] = useState(false);
  // A click on `[n]` in the text brings this card into view and lights it for a moment.
  useEffect(() => {
    if (!pointed) return;
    card.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
    setFlash(true);
    const timer = setTimeout(() => setFlash(false), 1500);
    return () => clearTimeout(timer);
  }, [pointed]);

  return (
    <li ref={card} className={`source${flash ? " flash" : ""}`} data-source={source.number} id={`source-${source.number}`}>
      <button className="source-head" aria-expanded={expanded} onClick={toggle}>
        <span className="cite">{source.number}</span>
        <span className="source-title">{sourceTitle(source)}</span>
        {sourcePlace(source) && <span className="source-place">{sourcePlace(source)}</span>}
      </button>
      {expanded && (
        <div className="source-body">
          <blockquote className="passage">{source.text}</blockquote>
          <div className="source-links">
            {isOpenable(source) ? (
              <a href={source.link} target="_blank" rel="noreferrer noopener">
                Open the article in Kiwix
              </a>
            ) : bookUrl(source) ? (
              <a href={bookUrl(source)!} target="_blank" rel="noreferrer noopener">
                Open the book{firstPage(source) !== null ? ` at page ${firstPage(source)}` : ""} ({fileName(source.link)})
              </a>
            ) : (
              source.link && <span>File: {fileName(source.link)}</span>
            )}
          </div>
        </div>
      )}
    </li>
  );
}

function DetailsPanel({ answer }: { answer: AnswerInfo }) {
  const d = detailsOf(answer);
  const given = allSources(answer);
  const cited = new Set(answer.cited);
  return (
    <div className="details" aria-label="Details of this answer">
      <dl>
        <dt>Model</dt>
        <dd>{answer.model}</dd>
        {d.noSearch ? (
          <>
            <dt>Search</dt>
            <dd>none: this answer came from the model alone</dd>
          </>
        ) : (
          <>
            <dt>Keywords for Wikipedia</dt>
            <dd>
              {d.keywords || "none"}
              {d.keywordsNote && <small> ({d.keywordsNote})</small>}
            </dd>
          </>
        )}
        {d.counts.length > 0 && (
          <>
            <dt>Found</dt>
            <dd>
              <Numbers rows={d.counts.map(([label, value]) => [label, String(value)])} />
            </dd>
          </>
        )}
        {d.searchTimes.length > 0 && (
          <>
            <dt>Time of the search</dt>
            <dd>
              <Numbers rows={d.searchTimes.map(([label, value]) => [label, timeText(value)])} />
            </dd>
          </>
        )}
        {d.modelTimes.length > 0 && (
          <>
            <dt>Time of the model</dt>
            <dd>
              <Numbers rows={d.modelTimes.map(([label, value]) => [label, timeText(value)])} />
            </dd>
          </>
        )}
        {d.tokens.length > 0 && (
          <>
            <dt>Tokens</dt>
            <dd>
              <Numbers rows={d.tokens.map(([label, value]) => [label, value.toLocaleString("en-US")])} />
            </dd>
          </>
        )}
        {d.notes.length > 0 && (
          <>
            <dt>Notes</dt>
            <dd>{d.notes.join(" ")}</dd>
          </>
        )}
        {d.unknownCitations.length > 0 && (
          <>
            <dt>Marks without a passage</dt>
            <dd>The answer cites {d.unknownCitations.map((n) => `[${n}]`).join(", ")}, which was not given to the model.</dd>
          </>
        )}
      </dl>
      {given.length > 0 && (
        <>
          <h4>Passages given to the model</h4>
          <table className="passages">
            <thead>
              <tr>
                <th>#</th>
                <th>Passage</th>
                <th>Score</th>
                <th>Cited</th>
              </tr>
            </thead>
            <tbody>
              {given.map((source) => (
                <tr key={source.number} className={cited.has(source.number) ? "is-cited" : ""}>
                  <td>{source.number}</td>
                  <td>
                    {sourceTitle(source)}
                    {source.where && <small> · {source.where}</small>}
                    {source.kind === "books" && <small className="kind"> · book</small>}
                  </td>
                  <td>{source.score === null ? "–" : source.score.toFixed(3)}</td>
                  <td>{cited.has(source.number) ? "yes" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      <p className="trace">
        {answer.trace_url ? (
          <a href={answer.trace_url} target="_blank" rel="noreferrer noopener">
            Open the trace in Langfuse
          </a>
        ) : (
          "No trace: tracing was off when this answer was made."
        )}
      </p>
    </div>
  );
}

function Numbers({ rows }: { rows: [string, string][] }) {
  return (
    <ul className="numbers">
      {rows.map(([label, value]) => (
        <li key={label}>
          <span>{label}</span> <b>{value}</b>
        </li>
      ))}
    </ul>
  );
}
