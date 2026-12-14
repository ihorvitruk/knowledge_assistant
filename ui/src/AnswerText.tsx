import ReactMarkdown from "react-markdown";
import remarkBreaks from "remark-breaks";
import remarkGfm from "remark-gfm";
import { citationsToLinks } from "./thread";

const CITE = "#cite-";

/**
 * The answer as Markdown (bold, lists, code, tables). Raw HTML in the text is not rendered: react-markdown shows it as text.
 * `[n]` marks become links to `#cite-n` (see `citationsToLinks`) and are drawn here as small badges; step 19 makes a badge open its source.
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
              <span className="cite" data-source={href.slice(CITE.length)}>
                {children}
              </span>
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

/** Only web and mail links stay links; `javascript:` and the like are dropped. */
function defaultUrl(url: string): string {
  return /^(https?:|mailto:|#|\/)/i.test(url) ? url : "";
}
