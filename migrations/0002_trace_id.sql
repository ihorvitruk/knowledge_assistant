-- Step 19: the Langfuse trace of an answer, so the details panel can link to it (story 7.3).
-- NULL for answers made while tracing was off, and for every answer saved before this file.
ALTER TABLE answer_details ADD COLUMN trace_id text;
