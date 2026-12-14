# How to rate an answer

Rate every answer you read closely. A rating is worth something only if it means the same thing every time, and a
thumbs-down is worth most when it can later become an eval question. This guide is shown in the chat, next to the
rating buttons ("How to rate").

## Thumbs up

Give a thumbs up when all three hold:

1. **It is right.** What the answer says is true, as far as you can tell from the sources or from what you know.
2. **Every claim is cited.** Each fact has a `[n]` mark, and the passage behind that mark does support it.
3. **It found what a manual search would find.** You do not know a book or an article in the library that would have
   made the answer better or fuller.

An honest "I don't know" is also a thumbs up when the library really holds nothing on the question.

## Thumbs down

Give a thumbs down for any of these:

- **A wrong or made-up fact.** The answer says something that is false, or that no passage says.
- **A claim with no citation**, or a citation whose passage does not say it.
- **A missed source.** You know a book or an article in the library that holds the answer, and it was not used.
- **The wrong language.** The answer is not in the language of the question.
- **"I don't know" when the sources did hold the answer.**

If an answer is partly good, choose by the worst fault: a wrong fact outweighs good style.

## What to write in the comment

A comment is optional for a thumbs up and strongly advised for a thumbs down. Write what an eval question needs:

- **What was wrong**, in one sentence ("the answer says 10 minutes; the handbook says 1 minute").
- **What the right answer is**, as short as you can.
- **Where it is**: the book and page, or the article, that holds the right answer ("Water Handbook, p. 12").
- **The kind of fault**, in a word: `wrong fact`, `no citation`, `missed source`, `wrong language`, `false refusal`.

With those four, Claude can write the question, the expected answer and the expected sources, and you check them
(story 5.2). Without them the rating still counts, but the answer cannot become a test.

## What happens to a rating

It is saved with the chat and shown again when you open it. If tracing is on, it is also sent to the answer's trace
in Langfuse as a score named `user-rating`. `knowledge_assistant ratings export --rating down` lists the answers you
rated down, with their sources, for building new eval questions.
