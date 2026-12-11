# Implementation Plan: Athena Memory and Adaptive Personality

## Overview

This plan implements person recognition by name, adaptive personality, and a learning engine for Athena. It follows the existing backend patterns (SQLAlchemy async, FastAPI routers, LangGraph nodes, Redis caching) and integrates into the current agent pipeline. The implementation is ordered so each step builds on the previous one and is immediately testable.

## Tasks

- [x] 1. Create Person and LearnedFact database models
  - [x] 1.1 Create `backend/app/models/person.py` with Person SQLAlchemy model
    - Fields: id (UUID PK), user_id (FK to users.id), name (String 100), nicknames (JSON), personality_config (JSON), preferences (JSON), created_at, last_interaction, total_interactions
    - UniqueConstraint on (user_id, name)
    - Relationship to User (back_populates="persons") and LearnedFact (cascade delete-orphan)
    - _Requirements: 1.1, 1.2, 1.3, 1.4_

  - [x] 1.2 Create `backend/app/models/learned_fact.py` with LearnedFact SQLAlchemy model
    - Fields: id (UUID PK), person_id (FK to persons.id, ondelete CASCADE), category (String 20), content (Text), confidence (Float default 0.5), source (String 20 default "inferred"), learned_at, last_reinforced, reinforcement_count (default 1), is_sensitive (default False)
    - Relationship to Person (back_populates="learned_facts")
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 1.3 Update `backend/app/models/__init__.py` to export Person and LearnedFact, and add `persons` relationship to User model
    - Add `persons: Mapped[list["Person"]] = relationship(...)` to User in `user.py`
    - Import and export new models in `__init__.py`
    - _Requirements: 1.2_

  - [x] 1.4 Create Alembic migration for persons and learned_facts tables
    - Run `alembic revision --autogenerate -m "add persons and learned_facts"`
    - Verify generated migration includes both tables, FKs, and unique constraint
    - _Requirements: 1.1, 2.1_

  - [ ]* 1.5 Write property tests for data model defaults and cascade delete
    - **Property 2: Creation Defaults Consistency**
    - **Property 3: Cascade Delete Integrity**
    - **Validates: Requirements 1.4, 2.2, 2.3, 3.5, 8.3, 8.4**

- [x] 2. Implement Person CRUD API
  - [x] 2.1 Create Pydantic schemas in `backend/app/api/schemas/person.py`
    - PersonalityConfig, CreatePersonRequest, UpdatePersonRequest, PersonResponse, PersonDetailResponse, FactResponse
    - Validation: formality/humor in [0.0, 1.0], detail_level enum, name length
    - _Requirements: 7.1_

  - [x] 2.2 Create `backend/app/api/persons.py` router with CRUD endpoints
    - GET / — list persons for current user
    - POST / — create person (check name uniqueness, return 409 on conflict)
    - GET /{person_id} — get person with facts (return 404 if not owned by user)
    - PUT /{person_id} — update person fields
    - DELETE /{person_id} — delete person and cascade facts
    - GET /{person_id}/facts — list facts ordered by confidence desc
    - DELETE /{person_id}/facts/{fact_id} — delete specific fact (404 if cross-person)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 4.1, 4.2, 4.3_

  - [x] 2.3 Register persons router in `backend/app/api/__init__.py`
    - `router.include_router(persons_router, prefix="/persons", tags=["persons"])`
    - _Requirements: 3.1_

  - [ ]* 2.4 Write property tests for Person API
    - **Property 1: Name Uniqueness Constraint**
    - **Property 4: Person List Isolation**
    - **Property 5: Person Update Round-Trip**
    - **Property 6: Facts Ordered by Effective Confidence**
    - **Property 7: Cross-Person Fact Access Denied**
    - **Validates: Requirements 1.3, 3.1, 3.4, 3.6, 3.7, 4.1, 4.3**

- [x] 3. Checkpoint - Verify models and API
  - Ensure all tests pass, ask the user if questions arise.
  - Run the app, verify /api/v1/persons/ endpoints respond correctly with auth

- [ ] 4. Implement Identity Resolver
  - [x] 4.1 Create `backend/app/core/identity.py` with name extraction logic
    - Define NAME_PATTERNS regex list for Portuguese identification phrases
    - Implement `extract_person_name(message: str) -> str | None` using regex patterns
    - Implement `match_person_by_name(user_id: str, name: str) -> Person | None` DB query (case-insensitive match on name and nicknames)
    - _Requirements: 5.1, 5.2, 5.3_

  - [x] 4.2 Implement Redis person caching in `backend/app/core/identity.py`
    - `check_redis_person_cache(user_id, conversation_id) -> str | None`
    - `cache_person_in_redis(user_id, conversation_id, person_id)` with 7-day TTL
    - _Requirements: 12.1, 12.2, 12.3_

  - [x] 4.3 Implement `identify_person_node(state: AgentState) -> AgentState` LangGraph node
    - Check Redis cache first; if hit, populate state with person_id/person_name
    - If cache miss, extract name from message, match in DB
    - On match: update state, cache in Redis, update last_interaction and total_interactions
    - On no match: leave person_id/person_name as None
    - _Requirements: 5.4, 5.5, 12.1, 12.2_

  - [ ]* 4.4 Write property tests for Identity Resolver
    - **Property 8: Name Pattern Extraction**
    - **Property 9: Name Matching Correctness**
    - **Property 10: Interaction Counter Invariant**
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**

- [ ] 5. Implement Personality Adapter
  - [x] 5.1 Create `backend/app/core/personality.py` with prompt building logic
    - `compute_effective_confidence(fact: LearnedFact) -> float` — apply decay formula
    - `build_dynamic_prompt(person: Person, facts: list[LearnedFact]) -> str` — full prompt
    - `_format_personality_instructions(config: dict) -> str` — map config to LLM instructions
    - `_format_facts_context(person_name: str, facts: list[LearnedFact]) -> str` — top 20 non-sensitive facts
    - Handle default case: return ATHENA_PERSONALITY_PROMPT when person is None
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 7.2, 7.3, 7.4, 7.5_

  - [ ]* 5.2 Write property tests for Personality Adapter
    - **Property 11: Dynamic Prompt Composition**
    - **Property 12: Personality Config to Prompt Mapping**
    - **Property 13: Confidence Decay Formula**
    - **Validates: Requirements 6.1, 6.2, 6.4, 7.1, 7.2, 7.3, 10.1, 10.2**

- [x] 6. Checkpoint - Verify identity and personality
  - Ensure all tests pass, ask the user if questions arise.
  - Verify identity resolution works end-to-end with test data

- [ ] 7. Implement Learning Engine
  - [x] 7.1 Create `backend/app/core/learning.py` with fact extraction logic
    - Define FACT_EXTRACTION_PROMPT for LLM-based extraction
    - `extract_facts_from_conversation(user_message: str, assistant_response: str) -> list[ExtractedFact]`
    - Parse LLM JSON response, validate with Pydantic ExtractedFact model
    - _Requirements: 8.1, 8.2_

  - [x] 7.2 Implement fact storage and reinforcement in `backend/app/core/learning.py`
    - `store_or_reinforce_fact(person_id: str, extracted_fact: ExtractedFact) -> None`
    - For new facts: create LearnedFact with appropriate confidence/source based on is_explicit
    - For existing equivalent facts: increment confidence by 0.1 (cap at 1.0), update last_reinforced, increment reinforcement_count
    - Semantic equivalence check: use LLM for comparison (simple prompt)
    - _Requirements: 8.3, 8.4, 9.1, 9.2, 9.3_

  - [x] 7.3 Implement `run_learning_extraction(person_id, user_message, assistant_response)` as async entry point
    - Wrap extraction + storage in try/except, log errors but never raise
    - Called via `asyncio.create_task()` from store_context_node
    - _Requirements: 8.5_

  - [ ]* 7.4 Write property tests for Learning Engine
    - **Property 14: Fact Reinforcement**
    - **Validates: Requirements 9.1, 9.2**

- [ ] 8. Implement Forget Commands
  - [x] 8.1 Add forget command handling in `backend/app/core/learning.py`
    - Define FORGET_PATTERNS regex list
    - `detect_forget_command(message: str) -> tuple[bool, str | None]` — returns (is_forget, specific_content_or_None)
    - `handle_forget_command(person_id: str, message: str) -> str | None` — process forget, return confirmation or "not found" message
    - Generic forget: delete most recent fact by learned_at
    - Specific forget: match content using simple string containment or LLM
    - _Requirements: 11.1, 11.2, 11.3, 11.4_

  - [ ]* 8.2 Write property tests for forget commands
    - **Property 15: Generic Forget Deletes Most Recent**
    - **Validates: Requirements 11.1**

- [ ] 9. Integrate into LangGraph pipeline
  - [x] 9.1 Extend AgentState TypedDict in `backend/app/core/agent.py`
    - Add `person_id: str | None` and `person_name: str | None` fields
    - _Requirements: 13.2_

  - [x] 9.2 Update `_build_graph()` to insert identify_person node before classify
    - New flow: identify_person → classify → route → handler → store → learning_extraction → END
    - Import identify_person_node from identity module
    - _Requirements: 13.1_

  - [x] 9.3 Update `handle_conversation_node` to use Personality Adapter
    - When state["person_id"] is set: load Person + facts from DB, call build_dynamic_prompt
    - When state["person_id"] is None: use default ATHENA_PERSONALITY_PROMPT
    - Also check for forget commands before generating response
    - _Requirements: 6.1, 6.3, 13.3_

  - [x] 9.4 Update `store_context_node` to trigger Learning Engine
    - After storing messages, if state["person_id"] is set: call `asyncio.create_task(run_learning_extraction(...))`
    - _Requirements: 8.5, 13.4_

- [x] 10. Final checkpoint - Full integration verification
  - Ensure all tests pass, ask the user if questions arise.
  - Test complete flow: "Athena, é o João" → personalized response → fact learning → forget command
  - Verify Redis caching works (second message in same session uses cached person)
  - Verify API endpoints for persons and facts management

## Task Dependency Graph

```json
{
  "waves": [
    {
      "name": "Wave 1 - Data Layer",
      "tasks": ["1"],
      "description": "Database models for Person and LearnedFact"
    },
    {
      "name": "Wave 2 - API Layer",
      "tasks": ["2"],
      "description": "CRUD endpoints for person management"
    },
    {
      "name": "Wave 3 - Verify Models & API",
      "tasks": ["3"],
      "description": "Checkpoint to validate data and API layers"
    },
    {
      "name": "Wave 4 - Core Logic",
      "tasks": ["4", "5"],
      "description": "Identity Resolver and Personality Adapter can be built in parallel"
    },
    {
      "name": "Wave 5 - Verify Core Logic",
      "tasks": ["6"],
      "description": "Checkpoint to validate identity and personality"
    },
    {
      "name": "Wave 6 - Learning & Forget",
      "tasks": ["7", "8"],
      "description": "Learning Engine and Forget Commands"
    },
    {
      "name": "Wave 7 - Integration",
      "tasks": ["9"],
      "description": "Wire everything into the LangGraph pipeline"
    },
    {
      "name": "Wave 8 - Final Verification",
      "tasks": ["10"],
      "description": "End-to-end integration validation"
    }
  ]
}
```

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document
- The implementation uses Python with the existing tech stack (FastAPI, SQLAlchemy async, LangGraph, Redis, OpenAI)
- No new dependencies are required — all functionality uses existing installed packages
- Voice ID (Phase 3) is explicitly excluded from this spec
