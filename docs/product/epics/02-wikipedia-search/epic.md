# Epic 2: Wikipedia search

Status: released in V1: 10 of 11 acceptance criteria met, 1 partly met (`docs/release/v1.md`)

The assistant searches every ZIM file in `library/zim/` through a local Kiwix server, with the question's
keywords turned into English first, and passes the best passages on with links Ihor can open.

## Stories

- [2.1 Configure the ZIM files](stories/2.1-configure-the-zim-files.md)
- [2.2 Turn the question into English keywords](stories/2.2-turn-the-question-into-english-keywords.md)
- [2.3 Search and read the articles](stories/2.3-search-and-read-the-articles.md)

## Out of this epic

An own vector index over Wikipedia, pictures, ZIM files in other languages chosen by the question's language.
