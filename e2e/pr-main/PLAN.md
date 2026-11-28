# Test plan: main

## Understanding of the PR
The current branch is `main`, matching the base branch, so there is no committed diff to compare; this plan covers the uncommitted changes. The changes are backend-focused: they update the chat graph and `POST /api/chat`, add dense-plus-sparse retrieval and ingestion into versioned Qdrant collections, and preserve the existing teaching UI/API flow that marks chapter chunks as studied. Browser checks use the existing chat and teaching controls; API assertions verify request/response data and retrieval effects.

## Deduced behavior
- A clean chat request passes through query condensation before topic classification and retrieval. With no memory, the original question becomes the standalone query without an LLM condensation call.
- With memory, follow-up references are resolved into a standalone question for classification, retrieval, grading, answer generation, and validation retry; the original question is what the API adds to conversation memory.
- Topic classification uses structured decisions. If structured output is unavailable, only an exact affirmative first token passes; malformed or ambiguous output fails closed.
- Retrieval considers seen chunks only. Dense and BM25 sparse rankings are fused with reciprocal-rank fusion; `RAG_CANDIDATE_K` controls candidates and sparse retrieval can be disabled with `RAG_HYBRID`.
- One structured chunk-grading call returns relevant candidate indices. Invalid indices are ignored, and no more than `RAG_TOP_K` chunks are used for the answer.
- No relevant chunks produce `can't find answer, sorry bro` with HTTP 200 and no citation line. Off-topic questions produce `not applicable, i wasn't made for that`.
- Citations are deduplicated and sorted, and identify only used chunks as `Module X, Chapter Y, Page Z`.
- Studying a chapter updates the `seen` payload in both configured collections; newly studied chunks are searchable immediately.
- Chunk text includes the chapter title before indexing. Dense and sparse indexes use separate v2 collections by default, while the previous collection is kept for rollout verification.

## Setup
- Base branch: `main` (`origin/HEAD`); current branch: `main`; committed changes since base: None.
- Base URL / API URL / start command: `http://localhost:8000`; `uvicorn frontend.server:app` (or start the app with Docker Compose).
- Login: No login required; use an anonymous browser session. There are no role-based chat or teaching restrictions in the changed routes. No passwords or tokens are required.
- Test data: Seed study PDFs through the ingestion pipeline into isolated dense and sparse Qdrant collections. Use the teaching endpoint/UI to mark a chapter studied. Use deterministic fake LLM responses for exact behavior assertions; use a configured provider only for optional smoke checks. For volume, use the full chapter set and make 20 sequential chat requests.

## Decisions from the interview
| # | Question | Answer |
|---|----------|--------|
| 1 | Login and roles | No login required; anonymous user. Base URL `http://localhost:8000`; start with `uvicorn frontend.server:app` or Docker Compose. |
| 2 | Test data and volume seed approach | Seed PDFs through ingestion into a test Qdrant collection; mark a chapter studied via `/api/teach/next`. Use the full chapter set for volume. |
| 3 | LLM used for tests | Fixed/fake LLM for exact-text assertions; real provider only for smoke checks. |
| 4 | No-evidence response | Exact text `can't find answer, sorry bro`, HTTP 200, no citation line. |
| 5 | Follow-up behavior | Retrieval uses the condensed query; memory stores the original user text. |
| 6 | Citation format | Deduplicate, sort, and join with `, ` inside `— *Source: ...*`. |
| 7 | Newly studied chunk availability | Available immediately, without restarting. |
| 8 | Volume load | 20 sequential chat requests against the full seeded chapter set; record timings only. |
| 9 | Cross-encoder reranker | Out of scope for browser tests; covered by backend unit tests. |
| 10 | Legacy collection | Out of scope; the old collection is kept for manual rollout verification. |

## Test cases

### TC-01: Answer from a studied chapter with page citations
- Category: Ideal path
- Layer: both
- Role / preconditions: Anonymous user; app is running; isolated v2 dense and sparse collections are populated; at least one source chapter is marked studied.
- Test data: A deterministic fake LLM classifies the query as financial, selects known relevant chunk indices, produces an answer, and passes answer validation. Selected chunks have module, chapter, and page metadata.
- Steps:
  1. In the browser, enter a question whose answer appears in a studied chapter and click **Send**.
  2. Repeat the request directly against `POST /api/chat` with `{"query":"<same question>"}`.
  3. Inspect the response and the chat message rendered in the browser.
- Expected result: API returns HTTP 200 with a JSON `response` string. The UI shows the answer and a source line containing the deduplicated/sorted `Module X, Chapter Y, Page Z` citations for selected chunks only.
- Covers: `graph/chat_nodes.py`; `/api/chat`; `RAG_TOP_K`; page-level citations.

### TC-02: Resolve a follow-up and retain the original question
- Category: Ideal path
- Layer: both
- Role / preconditions: Anonymous user; chat memory contains a preceding question and answer; deterministic fake LLM configured to condense the follow-up.
- Test data: Prior exchange establishes a subject; follow-up is context-dependent, such as `And what about its risks?`; fake LLM returns a standalone question naming that subject.
- Steps:
  1. Send the follow-up through the browser or `POST /api/chat`.
  2. Verify the fake LLM receives the memory and original follow-up at the condensation node.
  3. Verify topic classification, retrieval, grading, answer generation, and validation use the returned standalone question.
  4. Inspect the memory service/API test fixture after the request.
- Expected result: The answer is grounded in the standalone query, while the memory entry contains the original user text and the response.
- Covers: `condense_query_node`; `standalone_query`; `/api/chat`; interview decision #5.

### TC-03: No-memory chat bypasses query condensation
- Category: Edge case
- Layer: API
- Role / preconditions: Anonymous user; memory formatter returns an empty string; deterministic fake LLM is instrumented by invocation purpose.
- Test data: A standalone financial question and a known seen chunk.
- Steps:
  1. Send the question to `POST /api/chat`.
  2. Inspect fake LLM calls and the graph state captured by the test harness.
- Expected result: No condensation call is made; `standalone_query` equals the original question; later topic, retrieval, grading, and answer calls proceed normally.
- Covers: `condense_query_node`; no-memory branch.

### TC-04: Reject an off-topic question
- Category: Edge case
- Layer: both
- Role / preconditions: Anonymous user; deterministic fake LLM returns structured `decision=false`.
- Test data: A clearly non-financial question.
- Steps:
  1. Submit the question in the browser.
  2. Send the same request directly to `POST /api/chat`.
  3. Inspect the fake retrieval call count.
- Expected result: API returns HTTP 200 with `response` equal to `not applicable, i wasn't made for that`; the UI displays that response; retrieval and answer generation are not called.
- Covers: structured topic gate; `/api/chat`.

### TC-05: Malformed structured gate output fails closed
- Category: Edge case
- Layer: API
- Role / preconditions: Anonymous user; test provider does not support structured output and returns raw text.
- Test data: Exercise raw outputs `NO but YES appears later`, `YES-ish`, empty output, and a valid affirmative first token. Configure fallback output for the topic gate and answer validator.
- Steps:
  1. Submit each case through `POST /api/chat`.
  2. Confirm structured parsing is unavailable so the strict fallback is used.
  3. Observe whether retrieval was invoked.
- Expected result: Ambiguous, malformed, empty, and non-exact tokens fail closed; an exact affirmative first token passes. No substring later in the response may turn a negative into a positive.
- Covers: `graph/structured.py`; strict fallback behavior.

### TC-06: No relevant candidate returns the agreed fallback
- Category: Edge case
- Layer: both
- Role / preconditions: Anonymous user; at least one studied chunk is retrievable, but the fake grader returns an empty relevant-index list.
- Test data: Any financial question with no matching evidence among returned candidates.
- Steps:
  1. Submit the question in the browser and directly to `POST /api/chat`.
  2. Inspect the response and ensure answer generation is skipped.
- Expected result: HTTP 200 with exact response `can't find answer, sorry bro`; no citation line is present and the UI shows the same text.
- Covers: one-call chunk grading; no-evidence behavior; interview decision #4.

### TC-07: Grade candidate indices, ignore invalid indices, and cap answer context
- Category: Edge case
- Layer: API
- Role / preconditions: Anonymous user; `RAG_CANDIDATE_K` is greater than `RAG_TOP_K`; deterministic fake grader returns relevant, duplicate, negative, and out-of-range indices.
- Test data: Candidate chunks have distinct page metadata; fake grader returns a mixed index list whose valid unique relevant chunks exceed `RAG_TOP_K`.
- Steps:
  1. Send a financial query to `POST /api/chat`.
  2. Inspect the grader call, answer-generation context, response citations, and graph diagnostics.
- Expected result: Grading is one call over the candidate set. Invalid indices are ignored, each valid candidate is used at most once, no more than `RAG_TOP_K` chunks reach answer generation, and citations refer only to used chunks.
- Covers: `RAG_CANDIDATE_K`, `RAG_TOP_K`, `RelevantChunks`, citations.

### TC-08: Exclude unseen chunks from dense and sparse retrieval
- Category: Edge case
- Layer: API
- Role / preconditions: Anonymous user; isolated dense and sparse collections contain matching seen and unseen chunks.
- Test data: Seen and unseen chunks with distinct text and page metadata; same query matches both.
- Steps:
  1. Submit the query through `POST /api/chat` with hybrid retrieval enabled.
  2. Assert at the Qdrant query boundary that both dense and sparse searches receive the `metadata.seen == true` filter.
  3. Repeat with `RAG_HYBRID=false` and verify dense-only retrieval still filters unseen chunks.
- Expected result: No unseen chunk influences the returned candidate set, answer, or citations in either mode.
- Covers: `ingestion/store.py`; seen filters on both retrieval indexes; `RAG_HYBRID`.

### TC-09: Ingest versioned dense and sparse indexes idempotently
- Category: Ideal path
- Layer: API
- Role / preconditions: Qdrant is available; configured collection names point to isolated v2 test collections.
- Test data: Small PDF fixture with module/chapter metadata and recognizable chapter title and page content.
- Steps:
  1. Run the normal ingestion command against the fixture.
  2. Inspect both configured collections for matching point IDs, payload metadata, and content; verify the chapter title is prepended to chunk text.
  3. Run ingestion a second time and compare point counts and IDs.
- Expected result: Dense and sparse indexes contain corresponding chunks and required metadata; title is present in indexed text; rerunning the same source replaces deterministic IDs without duplicating points; the legacy collection remains unchanged.
- Covers: `ingestion/chunker.py`, `ingestion/store.py`, `QDRANT_COLLECTION`, `RAG_SPARSE_COLLECTION`; interview decision #10.

### TC-10: Marking a chapter studied makes it immediately searchable
- Category: Ideal path
- Layer: both
- Role / preconditions: Anonymous user; v2 collections contain a chapter whose chunks are initially unseen; Redis progress is set to the chapter before it is studied.
- Test data: A chapter whose content has a known answer and page metadata; deterministic fake LLM.
- Steps:
  1. Call `POST /api/teach/next` or click **Next Chapter** and verify a chapter summary is shown.
  2. Immediately ask a question answered by that chapter using the browser chat or `POST /api/chat`.
  3. Inspect `seen` metadata in both collections.
- Expected result: Both indexes report `seen=true` for the chapter points; the subsequent chat request retrieves and answers from them without an app restart.
- Covers: `mark_chunks_seen`; `/api/teach/next`; `/api/chat`; interview decision #7.

### TC-11: Retry retrieval using the standalone query
- Category: Edge case
- Layer: API
- Role / preconditions: Anonymous user; a follow-up was condensed; fake LLM returns a non-descriptive first answer, then a valid one.
- Test data: Original follow-up and distinct standalone query; chunks relevant to the standalone query.
- Steps:
  1. Submit the follow-up using `POST /api/chat`.
  2. Force response validation to fail once, then pass on retry.
  3. Inspect both retrieval calls and the final response.
- Expected result: The retry searches with the standalone query, not the context-dependent original wording; the final response and citations follow the successful attempt.
- Covers: `validate_response_node`; retry routing; `standalone_query`.

### TC-12: Validate missing and empty chat input
- Category: Edge case
- Layer: both
- Role / preconditions: Anonymous user; app is running.
- Test data: Missing `query`, empty string, whitespace-only string, and a normal query.
- Steps:
  1. Submit each case directly to `POST /api/chat`.
  2. Attempt to submit an empty input through the browser.
- Expected result: Missing `query` returns request-validation HTTP 422; empty/whitespace requests follow the handler's empty-question response without retrieval; browser Send remains disabled for an empty input.
- Covers: chat request validation and empty-input handling.

### TC-13: Report provider or workflow failure without leaking provider details
- Category: Edge case
- Layer: both
- Role / preconditions: Anonymous user; test provider is configured to raise a controlled exception.
- Test data: A normal chat question that reaches the failing provider call.
- Steps:
  1. Submit the request directly to `POST /api/chat`.
  2. Repeat in the browser and observe the chat error message.
- Expected result: API returns HTTP 502 with the generic detail `Chat failed. Check provider and study material.`; provider exception details are not returned; the UI displays an error state and re-enables chat input.
- Covers: `/api/chat` exception handling; frontend error path.

### TC-14: Measure chat latency and request count
- Category: Performance
- Layer: both
- Role / preconditions: Anonymous user; seeded studied chapter; deterministic fake LLM for repeatability.
- Test data: One normal question with one successful answer.
- Steps:
  1. Record browser navigation-to-ready time.
  2. Record time from Send to visible answer.
  3. Record `POST /api/chat` response time and number of requests triggered by the chat action.
- Expected result: The request succeeds and the answer/citations are correct. Report measured timings and request count only; do not apply thresholds.
- Measure: Page readiness, action-to-answer, API response time, and request count.
- Covers: changed chat flow and end-to-end latency.

### TC-15: Exercise 20 sequential questions over the full chapter set
- Category: Volume
- Layer: both
- Role / preconditions: Anonymous user; full chapter set ingested in isolated v2 collections; studied chunks available; deterministic fake LLM.
- Test data: Full chapter set and 20 sequential questions spanning available studied chapters.
- Steps:
  1. Ask the 20 questions sequentially in the browser, recording each completion, or post each directly to `POST /api/chat`.
  2. Verify responses and citations against the seeded fixture data.
  3. Record per-request and total elapsed times.
- Expected result: All 20 requests complete without errors or missing/duplicate citations; each response uses only matching studied content. Report timings; do not apply thresholds.
- Measure: Per-request latency, total elapsed time, and count of successful responses.
- Covers: retrieval and grading under the interview-approved volume; interview decision #8.

Performance and volume cases record timings only; no thresholds are defined.

## Coverage matrix
| Changed behavior / endpoint / route / role / decision | Test cases |
|-------------------------------------------------------|------------|
| `POST /api/chat` response shape and UI rendering | TC-01, TC-04, TC-06, TC-13, TC-14 |
| Structured topic gate and strict fallback | TC-04, TC-05 |
| Follow-up condensation and standalone query propagation | TC-02, TC-03, TC-11 |
| Original question stored in chat memory | TC-02 |
| Seen-only dense retrieval and seen-only sparse retrieval | TC-08, TC-10 |
| BM25 sparse index and RRF candidate fusion | TC-01, TC-08, TC-09 |
| `RAG_HYBRID` dense-only mode | TC-08 |
| Candidate pool (`RAG_CANDIDATE_K`) and one-call grading | TC-07 |
| Relevant index filtering and `RAG_TOP_K` answer cap | TC-07 |
| No-evidence response and no citations | TC-06 |
| Page citations from chunks used only | TC-01, TC-06, TC-07 |
| Chapter-title prefix and versioned ingestion | TC-09 |
| Deterministic point IDs and repeat-ingestion behavior | TC-09 |
| `mark_chunks_seen` updates both collections | TC-10 |
| Teaching UI/API and immediate chat availability | TC-10 |
| Validation retry query | TC-11 |
| Empty and invalid chat requests | TC-12 |
| Generic provider failure behavior | TC-13 |
| Anonymous access; no role restrictions in changed routes | TC-01, TC-10, TC-12 |
| Performance and full-set volume | TC-14, TC-15 |
| Interview decisions #1–#10 | TC-01–TC-15 as listed above |

## Not covered / limits
- Cross-encoder behavior is excluded from browser tests per interview decision #9; cover it with backend tests when `RAG_RERANK=true`.
- The legacy `zerodha-varsity` collection is not tested, per interview decision #10; retain it for manual rollout verification.
- No RBAC matrix or unauthorized-user cases apply: the changed chat and teaching endpoints expose no role-based access check.
- Provider quality is not deterministic; exact wording is asserted only with the agreed fixed/fake LLM. Real-provider checks are smoke tests and should assert response structure, not exact prose.
- Qdrant server-version compatibility and live deployment index migration cannot be fully established by browser tests; test against the same Qdrant version as deployment and verify v2 before switching traffic.
