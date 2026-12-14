-- The chat store (ADR 0010, story 4.3): chats, their messages, and what an answer was made from.
-- Ratings are not here: step 20 adds them in a later numbered file.

CREATE TABLE chats (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title      text        NOT NULL,                   -- the first question, cut short
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()      -- moves when a message is added: the side list sorts by it
);

CREATE INDEX chats_by_update ON chats (updated_at DESC);

CREATE TABLE messages (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chat_id    bigint      NOT NULL REFERENCES chats (id) ON DELETE CASCADE,
    position   integer     NOT NULL CHECK (position >= 1),   -- the order in the chat, from 1
    role       text        NOT NULL CHECK (role IN ('question', 'answer')),
    content    text        NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (chat_id, position)
);

-- What the answer panel of story 4.2 shows. Only answers have a row here.
CREATE TABLE answer_details (
    message_id bigint PRIMARY KEY REFERENCES messages (id) ON DELETE CASCADE,
    model      text  NOT NULL,                          -- the model that wrote the answer
    keywords   text  NOT NULL DEFAULT '',               -- the English keywords used for Wikipedia
    cited      jsonb NOT NULL DEFAULT '[]',             -- the numbers of the sources the answer cites
    sources    jsonb NOT NULL DEFAULT '[]',             -- every passage given to the model, with its score
    details    jsonb NOT NULL DEFAULT '{}'              -- counts, notes, seconds, tokens
);
