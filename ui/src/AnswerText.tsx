import type { ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkBreaks from "remark-breaks";
import remarkGfm from "remark-gfm";
import { useCitations } from "./AnswerFooter";
import { citationsToLinks } from "./thread";

const CITE = "#cite-";

/**
 * The answer as Markdown (bold, lists, code, tables). Raw HTML in the text is not rendered: react-markdown shows it as text.
 * `[n]` marks become links to `#cite-n` (see `citationsToLinks`) and are drawn here as small badges; a badge opens its source when the answer has one (step 19).
 */
export function AnswerText({ text }: { text: string }) {
  return (
    <div className="answer-text">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkBreaks]}
        urlTransform={(url) => (url.startsWith(CITE) ? url : defaultUrl(url))}
        components={{
          a: ({ href, children, ...rest }) =>
            href?.startsWith(CITE) ? (
              <Badge number={Number(href.slice(CITE.length))}>{children}</Badge>
            ) : (
              <a href={href} target="_blank" rel="noreferrer noopener" {...rest}>
                {children}
              </a>
            ),
        }}
      >
        {citationsToLinks(text)}
      </ReactMarkdown>
    </div>
  );
}

/** A `[n]` mark. It is a button when the answer has the passage n and cites it; otherwise it only looks like a mark. */
function Badge({ number, children }: { number: number; children: ReactNode }) {
  const citations = useCitations();
  if (citations?.cited.has(number)) {
    return (
      <button className="cite" data-source={number} title={`Show source ${number}`} aria-label={`Show source ${number}`} onClick={() => citations.open(number)}>
        {children}
      </button>
    );
  }
  return (
    <span className="cite" data-source={number}>
      {children}
    </span>
  );
}

/** Only web and mail links stay links; `javascript:` and the like are dropped. */
function defaultUrl(url: string): string {
  return /^(https?:|mailto:|#|\/)/i.test(url) ? url : "";
}
