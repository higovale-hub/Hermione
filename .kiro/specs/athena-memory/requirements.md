# Requirements Document

## Introduction

This document specifies requirements for the Athena Memory and Adaptive Personality feature (Phases 1 and 2 from the PRD). The feature enables Athena to recognize individual persons within a user account by name, maintain personalized profiles, adapt her personality per person, learn facts from conversations, and manage learned knowledge with confidence scoring and decay. Voice ID (Phase 3) is excluded from this scope.

## Glossary

- **System**: The Athena backend application comprising FastAPI, LangGraph agent, PostgreSQL, and Redis
- **Person**: An individual recognized by the system within a user account, with a unique profile and learned facts
- **User_Account**: The authenticated account (JWT) that owns one or more Person profiles
- **Person_Manager**: The component responsible for CRUD operations on Person profiles
- **Identity_Resolver**: The LangGraph node that identifies which Person is speaking based on name cues in the message
- **Personality_Adapter**: The component that builds a dynamic system prompt based on the identified Person's profile
- **Learning_Engine**: The component that extracts facts from conversations and stores them with confidence scores
- **Learned_Fact**: A piece of knowledge stored about a Person with a confidence score, category, and source
- **Confidence_Score**: A float value between 0.0 and 1.0 representing the system's certainty about a Learned_Fact
- **Confidence_Decay**: The process by which unreinforced Learned_Facts lose confidence over time
- **Personality_Config**: A JSON structure containing formality, humor, detail_level, and language_style settings for a Person
- **Forget_Command**: A user utterance instructing the system to delete specific learned knowledge

## Requirements

### Requirement 1: Person Data Model

**User Story:** As a developer, I want a Person data model in PostgreSQL, so that the system can persist person profiles with personality configuration and metadata.

#### Acceptance Criteria

1. THE System SHALL store Person records with fields: id (UUID), user_id (FK to users), name (string, max 100), nicknames (JSON array), personality_config (JSON), preferences (JSON), created_at (timestamp), last_interaction (timestamp), total_interactions (integer)
2. THE System SHALL enforce a foreign key relationship between Person.user_id and the existing User model
3. THE System SHALL enforce uniqueness of Person name within the same User_Account
4. WHEN a Person record is created, THE System SHALL set default values: personality_config as empty JSON, preferences as empty JSON, total_interactions as 0, created_at as current timestamp

### Requirement 2: Learned Fact Data Model

**User Story:** As a developer, I want a Learned_Fact data model, so that the system can persist knowledge extracted from conversations with confidence scoring.

#### Acceptance Criteria

1. THE System SHALL store Learned_Fact records with fields: id (UUID), person_id (FK to persons), category (enum: preference, routine, fact, relation), content (text), confidence (float 0.0-1.0), source (enum: explicit, inferred, corrected), learned_at (timestamp), last_reinforced (timestamp), reinforcement_count (integer), is_sensitive (boolean)
2. THE System SHALL enforce a foreign key relationship between Learned_Fact.person_id and Person.id with cascade delete
3. WHEN a Learned_Fact is created, THE System SHALL set default values: confidence as 0.5, source as inferred, reinforcement_count as 1, is_sensitive as false, learned_at as current timestamp

### Requirement 3: Person CRUD API

**User Story:** As a user, I want to manage person profiles through API endpoints, so that I can create, view, update, and delete persons associated with my account.

#### Acceptance Criteria

1. WHEN a GET request is made to /api/v1/persons/, THE Person_Manager SHALL return all Person records belonging to the authenticated User_Account
2. WHEN a POST request is made to /api/v1/persons/ with valid name and optional personality_config, THE Person_Manager SHALL create a new Person record associated with the authenticated User_Account
3. WHEN a GET request is made to /api/v1/persons/{person_id}, THE Person_Manager SHALL return the Person record with associated learned facts if the Person belongs to the authenticated User_Account
4. WHEN a PUT request is made to /api/v1/persons/{person_id} with updated fields, THE Person_Manager SHALL update the Person record if the Person belongs to the authenticated User_Account
5. WHEN a DELETE request is made to /api/v1/persons/{person_id}, THE Person_Manager SHALL delete the Person record and all associated Learned_Facts if the Person belongs to the authenticated User_Account
6. WHEN a request targets a Person that does not belong to the authenticated User_Account, THE Person_Manager SHALL return HTTP 404
7. WHEN a POST request attempts to create a Person with a name that already exists for the User_Account, THE Person_Manager SHALL return HTTP 409 with a descriptive error

### Requirement 4: Learned Fact API

**User Story:** As a user, I want to view and manage learned facts about persons, so that I can review what the system has learned and remove incorrect information.

#### Acceptance Criteria

1. WHEN a GET request is made to /api/v1/persons/{person_id}/facts, THE Person_Manager SHALL return all Learned_Fact records for the specified Person, ordered by confidence descending
2. WHEN a DELETE request is made to /api/v1/persons/{person_id}/facts/{fact_id}, THE Person_Manager SHALL delete the specified Learned_Fact if it belongs to the specified Person
3. WHEN a fact deletion request targets a Learned_Fact that does not belong to the specified Person, THE Person_Manager SHALL return HTTP 404

### Requirement 5: Person Identification by Name

**User Story:** As a user, I want Athena to recognize when I say my name, so that the system loads my personal profile for the conversation.

#### Acceptance Criteria

1. WHEN a message contains a name identification pattern (e.g., "é o João", "aqui é a Maria", "sou o Pedro"), THE Identity_Resolver SHALL extract the person name from the message
2. WHEN an extracted name matches a Person.name or any entry in Person.nicknames for the current User_Account, THE Identity_Resolver SHALL associate the current session with that Person
3. WHEN an extracted name does not match any known Person for the current User_Account, THE Identity_Resolver SHALL proceed without person identification and not create a new Person automatically
4. WHEN the Identity_Resolver identifies a Person, THE System SHALL store the person_id in the agent state for downstream nodes
5. WHEN the Identity_Resolver identifies a Person, THE System SHALL update Person.last_interaction to the current timestamp and increment Person.total_interactions by 1

### Requirement 6: Dynamic System Prompt

**User Story:** As a user, I want Athena to adapt her communication style based on my profile, so that conversations feel personalized and natural.

#### Acceptance Criteria

1. WHEN a Person is identified for the current session, THE Personality_Adapter SHALL build a dynamic system prompt incorporating the Person's personality_config (formality, humor, detail_level, language_style)
2. WHEN a Person is identified, THE Personality_Adapter SHALL include the top 20 Learned_Facts (by confidence, descending) that are not marked as is_sensitive in the system prompt context
3. WHEN no Person is identified for the current session, THE Personality_Adapter SHALL use the default static ATHENA_PERSONALITY_PROMPT
4. THE Personality_Adapter SHALL generate personalized greetings based on Person.preferences.wake_response when available

### Requirement 7: Adaptive Personality Configuration

**User Story:** As a user, I want to configure how Athena speaks to each person, so that each family member gets a tailored experience.

#### Acceptance Criteria

1. THE Personality_Config SHALL support the following adjustable parameters: formality (float 0.0-1.0), humor (float 0.0-1.0), detail_level (enum: concise, normal, detailed), language_style (enum: informal, neutral, formal)
2. WHEN formality is below 0.5, THE Personality_Adapter SHALL instruct the LLM to use informal language and casual tone
3. WHEN humor is above 0.5, THE Personality_Adapter SHALL instruct the LLM to incorporate light humor and playful remarks
4. WHEN detail_level is concise, THE Personality_Adapter SHALL instruct the LLM to provide brief and direct answers
5. WHEN detail_level is detailed, THE Personality_Adapter SHALL instruct the LLM to provide comprehensive explanations

### Requirement 8: Learning Engine - Fact Extraction

**User Story:** As a user, I want Athena to learn about me from our conversations, so that she remembers my preferences and facts about my life.

#### Acceptance Criteria

1. WHEN a conversation response is generated and a Person is identified, THE Learning_Engine SHALL analyze the conversation for extractable facts
2. THE Learning_Engine SHALL categorize extracted facts into: preference, routine, fact, or relation
3. WHEN a new fact is extracted, THE Learning_Engine SHALL store it as a Learned_Fact with initial confidence of 0.5 and source as inferred
4. WHEN a user explicitly states a fact (e.g., "meu aniversário é dia 15"), THE Learning_Engine SHALL store it with confidence of 0.9 and source as explicit
5. THE Learning_Engine SHALL execute asynchronously after response generation without blocking the response to the user

### Requirement 9: Fact Reinforcement

**User Story:** As a user, I want facts that I mention repeatedly to become more strongly associated with my profile, so that Athena becomes more confident in her knowledge over time.

#### Acceptance Criteria

1. WHEN the Learning_Engine extracts a fact that is semantically equivalent to an existing Learned_Fact for the same Person, THE Learning_Engine SHALL increase the existing fact's confidence by 0.1 (capped at 1.0)
2. WHEN a fact is reinforced, THE Learning_Engine SHALL update last_reinforced to the current timestamp and increment reinforcement_count by 1
3. THE Learning_Engine SHALL use semantic comparison (not exact string match) to detect equivalent facts

### Requirement 10: Confidence Decay

**User Story:** As a user, I want outdated facts to lose relevance over time, so that Athena's knowledge stays current and accurate.

#### Acceptance Criteria

1. WHEN a Learned_Fact has not been reinforced for more than 30 days, THE System SHALL reduce its confidence by 0.05 per additional 30-day period
2. THE System SHALL never reduce confidence below 0.1 through decay
3. WHEN a Learned_Fact's confidence reaches 0.1 through decay, THE System SHALL mark the fact for review but not automatically delete it
4. THE confidence decay SHALL be computed at query time rather than requiring a background job

### Requirement 11: Forget Commands

**User Story:** As a user, I want to tell Athena to forget specific things, so that I can control what information is retained about me.

#### Acceptance Criteria

1. WHEN a message contains a forget pattern (e.g., "esqueça isso", "apague isso", "esquece o que eu disse"), THE System SHALL identify and delete the most recently learned fact for the identified Person
2. WHEN a message contains a specific forget command referencing content (e.g., "esqueça que eu gosto de café"), THE System SHALL find and delete the matching Learned_Fact
3. WHEN a forget command is processed successfully, THE System SHALL confirm the deletion in the response
4. IF no matching fact is found for a forget command, THEN THE System SHALL inform the user that no matching information was found

### Requirement 12: Person Context in Redis

**User Story:** As a developer, I want person identification context cached in Redis, so that repeated interactions within a session do not require database lookups.

#### Acceptance Criteria

1. WHEN the Identity_Resolver identifies a Person, THE System SHALL store the person_id in the Redis session hash with a TTL of 7 days
2. WHEN a new message arrives for an active session, THE Identity_Resolver SHALL first check Redis for a cached person_id before performing name-based identification
3. WHEN a person is re-identified by name in an active session with a different cached person_id, THE System SHALL update the Redis cache with the new person_id

### Requirement 13: LangGraph Pipeline Integration

**User Story:** As a developer, I want the person identification to be integrated into the existing LangGraph pipeline, so that the identify_person node runs before intent classification.

#### Acceptance Criteria

1. THE System SHALL add an identify_person node to the LangGraph StateGraph that executes before the classify_intent node
2. THE identify_person node SHALL populate the agent state with person_id and person_name when identification succeeds
3. THE handle_conversation node SHALL use the Personality_Adapter to build the system prompt when person_id is present in the agent state
4. THE store_context node SHALL trigger the Learning_Engine asynchronously after storing messages when person_id is present in the agent state
