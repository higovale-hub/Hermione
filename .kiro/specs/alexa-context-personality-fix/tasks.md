# Implementation Plan

## Overview

This plan fixes the Alexa endpoint fast path which currently lacks conversation history, personality mode detection, person identification, and message storage. The approach uses the bug condition methodology: (1) exploration tests confirm the bug exists, (2) preservation tests capture baseline behavior, (3) implementation applies the fix, (4) verification confirms correctness and no regressions.

## Tasks

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Alexa Fast Path Missing Context and Personality
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the fast path lacks context, mode detection, person identification, and message storage
  - **Scoped PBT Approach**: Scope the property to IntentRequests with non-empty messages in non-mock mode (isBugCondition: input.type == "IntentRequest" AND input.message IS NOT empty AND NOT is_mock_mode_active())
  - Test that for any IntentRequest with a non-empty message:
    - (a) Conversation history from Redis is loaded and included as context in the LLM call
    - (b) Personality mode is detected appropriately (nerd/scientist/mixed) based on message content
    - (c) Person identification is attempted when person_name/personId is available
    - (d) max_tokens is set to at least 250
    - (e) User message and assistant response are stored in Redis and PostgreSQL after generation
  - Concrete failing cases to test on UNFIXED code:
    - Send "me fala sobre Python" then "me conta mais sobre isso" → second response has no Python context
    - Send "me explica como funciona a inflação" → mode is always "nerd" instead of "scientist"
    - Send request with person_name="Hugo" → response does not use name or person-specific facts
    - Send a message → Redis session key is NOT created/updated after interaction
  - Run test on UNFIXED code
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found to understand root cause
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Non-IntentRequest Behaviors Unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - **IMPORTANT**: Write these tests BEFORE implementing the fix
  - Observe behavior on UNFIXED code for non-buggy inputs (cases where isBugCondition returns false):
    - Observe: LaunchRequest without person_name returns greeting with should_end_session=false
    - Observe: LaunchRequest with person_name returns personalized greeting with should_end_session=false
    - Observe: SessionEndedRequest returns farewell response with should_end_session=true
    - Observe: IntentRequest with empty message returns "não entendi" response
    - Observe: Mock mode active → uses mock_process_message without real LLM calls
    - Observe: LLM timeout >6.5s returns graceful timeout message without crash
    - Observe: Exception during processing returns generic error response without internal details
    - Observe: Smart Home endpoints (/smarthome/discovery, /smarthome/control, /smarthome/state) function identically
  - Write property-based tests:
    - For all LaunchRequest inputs (with/without person_name): response matches observed greeting pattern, should_end_session=false
    - For all SessionEndedRequest inputs: response matches observed farewell pattern, should_end_session=true
    - For all IntentRequest inputs with empty/null message: response is "não entendi" pattern
    - For all requests in mock mode: mock_process_message is called, no real LLM invoked
    - For all timeout scenarios (>6.5s): graceful timeout message returned
    - For all exception scenarios: generic error response returned
  - Property-based testing generates many test cases for stronger preservation guarantees
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8_

- [x] 3. Implement Alexa fast path context and personality enrichment

  - [x] 3.1 Create `_alexa_prepare_context()` helper function
    - Create helper in `backend/app/api/alexa.py` that executes in parallel:
      - Load conversation history from Redis (session key: `session:{user_id}:{session_id}`)
      - Detect personality mode via keyword heuristics (with LLM fallback if low confidence, ~1s timeout)
      - Lookup person by person_name/personId if available (~50ms query)
    - Returns tuple: `(history_messages, mode, system_prompt)`
    - Individual timeout of ~2s for pre-loading operations with graceful fallback
    - Use asyncio.gather for parallel execution
    - _Bug_Condition: isBugCondition(input) where input.type == "IntentRequest" AND input.message IS NOT empty AND NOT is_mock_mode_active()_
    - _Expected_Behavior: Pre-loads context, mode, and person data in parallel before LLM call_
    - _Preservation: Must not affect non-IntentRequest paths_
    - _Requirements: 2.1, 2.3, 2.4_

  - [x] 3.2 Implement keyword-based personality mode detection
    - Implement `_detect_mode_by_keywords(message: str) -> tuple[str, float]` returning (mode, confidence)
    - Layer 1 (0ms): Keyword heuristic based on MODE_SELECTOR_PROMPT keywords
      - Scientist keywords: "explica", "como funciona", "por que", "ciência", "dados", "pesquisa", "estudo"
      - Mixed keywords: Combination of technical + casual markers
      - Default: "nerd" mode
    - Layer 2 (fallback, ~500ms): If confidence < 0.7, call `_detect_personality_mode()` with 1s timeout
    - Return detected mode string ("nerd", "scientist", "mixed")
    - _Bug_Condition: Mode is always fixed "nerd" in current fast path_
    - _Expected_Behavior: Detects appropriate mode based on message content_
    - _Preservation: Does not affect non-IntentRequest paths_
    - _Requirements: 2.3_

  - [x] 3.3 Implement person identification and dynamic prompt building
    - When person_name or personId is available in the Alexa request:
      - Query Person model by name (lightweight DB query)
      - If found: load LearnedFacts and call `build_dynamic_prompt(person, facts, mode)`
      - If not found: call `build_default_prompt_with_mode(mode)` + Alexa rules
    - Timeout of 1.5s for entire identification operation (fallback to default prompt)
    - _Bug_Condition: Person is never identified in current fast path_
    - _Expected_Behavior: Person identified → personalized prompt; not found → default prompt with mode_
    - _Preservation: Does not affect non-IntentRequest paths_
    - _Requirements: 2.4_

  - [x] 3.4 Enrich fast path with context loading and updated prompt
    - Load conversation history from Redis before LLM call (keyed by session_id)
    - Include history messages as prior conversation context in the LLM call
    - Replace hardcoded system prompt with dynamic prompt (from person or mode)
    - Append Alexa-specific rules to the system prompt
    - Increase max_tokens from 150 to 250
    - Relax "máximo 3 frases" to "máximo 4-5 frases"
    - Maintain conciseness instruction for voice output
    - Keep AGENT_TIMEOUT_SECONDS=6.5s for main LLM call
    - _Bug_Condition: No history loaded, no mode detection, no person, max_tokens=150_
    - _Expected_Behavior: Full contextual call with history, mode, person, max_tokens=250_
    - _Preservation: Timeout behavior and error handling unchanged_
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [x] 3.5 Implement fire-and-forget message storage
    - After generating response successfully:
      - Store user_message + assistant_message in Redis (fire-and-forget, non-blocking)
      - Redis key: `session:{user_id}:{session_id}` with TTL=3600, MAX_SESSION_MESSAGES=10
      - Persist to PostgreSQL via asyncio.create_task (fire-and-forget)
    - Use same logic as `_store_messages_in_redis()` from context.py
    - Storage failures must not block or crash the response
    - Emoji removal regex continues to be applied on final response text
    - _Bug_Condition: No messages stored after Alexa session_
    - _Expected_Behavior: Messages stored in Redis + PostgreSQL after each turn_
    - _Preservation: Storage failure does not affect response delivery_
    - _Requirements: 2.6_

  - [x] 3.6 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Alexa Fast Path With Context and Personality
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied:
      - Context is loaded and used for continuity
      - Mode is detected based on message content
      - Person is identified when available
      - max_tokens is 250
      - Messages are stored after interaction
    - Run bug condition exploration test from step 1
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

  - [x] 3.7 Verify preservation tests still pass
    - **Property 2: Preservation** - Non-IntentRequest Behaviors Unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run preservation property tests from step 2
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - Confirm all preserved behaviors are unchanged:
      - LaunchRequest greeting with/without person_name
      - SessionEndedRequest farewell
      - Timeout handling (>6.5s graceful message)
      - Error handling (generic error response)
      - Mock mode (mock_process_message used)
      - Smart Home endpoints (unaffected)
      - Empty message handling ("não entendi")

- [x] 4. Checkpoint - Ensure all tests pass
  - Run full test suite to verify no regressions
  - Confirm Property 1 (Bug Condition) test passes after fix
  - Confirm Property 2 (Preservation) tests still pass after fix
  - Verify response times remain within 8-second Alexa limit
  - Ensure all tests pass, ask the user if questions arise

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1", "2"] },
    { "id": 1, "tasks": ["3.1", "3.2", "3.3"] },
    { "id": 2, "tasks": ["3.4"] },
    { "id": 3, "tasks": ["3.5"] },
    { "id": 4, "tasks": ["3.6", "3.7"] },
    { "id": 5, "tasks": ["4"] }
  ]
}
```

## Notes

- Tasks 1 and 2 can be executed in parallel since they are independent observation tasks on unfixed code
- Implementation tasks 3.1, 3.2, and 3.3 can also be parallelized as they are independent helper functions
- Task 3.4 integrates all helpers and depends on 3.1-3.3 being complete
- Fire-and-forget storage (3.5) depends on the enriched fast path (3.4)
- Verification tasks (3.6, 3.7) must run after all implementation is complete
- All async operations use graceful fallbacks to maintain the 8-second Alexa response limit
- Property-based tests use Hypothesis framework (already available in the project via .hypothesis directory)
