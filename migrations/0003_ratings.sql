-- Step 20: Ihor's rating of an answer (stories 5.1 and 5.2): thumbs up or down, and a comment.
-- One rating per answer; rating again replaces it, and removing it deletes the row.
CREATE TABLE ratings (
    message_id    bigint      PRIMARY KEY REFERENCES messages (id) ON DELETE CASCADE,  -- the answer that is rated
    value         smallint    NOT NULL CHECK (value IN (1, -1)),                       -- 1 thumbs up, -1 thumbs down
    comment       text        NOT NULL DEFAULT '',                                     -- what was right or wrong
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    sent_to_trace boolean     NOT NULL DEFAULT false                                   -- the score reached Langfuse (story 7.3)
);
