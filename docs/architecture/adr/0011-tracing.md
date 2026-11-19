# ADR 0011: Tracing

Status: accepted, 2026-11-19

## Context

Every answer leaves a trace: a step per stage with its input, output and time, tokens and the prompt
for the LLM steps, the rating, and eval runs told apart from chat (Epic 7). It runs on the laptop.
The owner preferences name self-hosted Langfuse. Its Docker Compose setup is now Langfuse v4 and runs
a web app, a worker and several databases, among them ClickHouse and MinIO; its docs recommend at
least 4 cores and 16 GiB for the machine it runs on, and call it the simplest way to try Langfuse, not
a production setup ([Langfuse docs](https://langfuse.com/self-hosting/deployment/docker-compose)).
On a 48 GB laptop that also holds an 18 GB model, that weight matters.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. Langfuse, self-hosted | the LLM tracing tool most named in job posts; traces, scores for ratings, datasets and eval runs in one place | the heaviest stack: several containers and databases; memory to be measured |
| B. Arize Phoenix, self-hosted | built on OpenTelemetry; lighter to run; also has evals and datasets | less common in job posts; its storage and memory use still to be checked |
| C. OpenTelemetry with Jaeger | light and standard | no LLM views: no prompts, tokens or ratings shown as such |
| D. Our own tables in Postgres | nothing extra to run | we would rebuild a tracing tool |

## Decision

A, Langfuse, with the code traced through OpenTelemetry.

- Our functions (ADR 0007) are wrapped in OpenTelemetry spans with the GenAI conventions; Langfuse
  receives them over its OpenTelemetry endpoint.
- Ratings are sent as Langfuse scores on the answer's trace; eval runs carry their own tag.
- In the first tracing step we measure how much memory the Langfuse stack takes while the model is
  loaded. If it does not fit the memory budget, we switch to Phoenix: the spans stay the same, only the
  address they are sent to changes.

## Consequences

- Langfuse's Docker setup is pinned to a version and runs with no outside connection after the images
  are pulled; its telemetry is turned off.
- OpenTelemetry in our code is part of the observability lesson (story 7.5).
- The memory budget section counts Langfuse as one line, measured, not guessed.
