# Design Document: Athena Memory and Adaptive Personality

## Overview

This design implements person recognition (by name), adaptive personality, and a learning engine for the Athena assistant. The feature integrates into the existing LangGraph pipeline by adding an `identify_person` node before intent classification, building dynamic system prompts based on the identified person's profile, and running an async learning extraction step after response generation.

The system uses the existing stack: SQLAlchemy async models (PostgreSQL), Redis for session caching, and OpenAI for LLM-powered fact extraction. No new dependencies are required.

## Architecture

```mermaid
graph TD
    subgraph "LangGraph Pipeline (updated)"
        A[Input Message] --> B[identify_person]
        B --> C[classify_intent]
        C --> D{route_by_intent}
        D -->|conversation| E[handle_conversation]
        D -->|iot_command| F[handle_iot_command]
        E --> G[store_context]
        F --> G
        G --> H[learning_extraction]
        H --> I[END]
    end

    subgraph "Person Identification"
        B --> B1[Check Redis Cache]
        B1 -->|hit| B2[Load person_id from cache]
        B1 -->|miss| B3[Regex name extraction]
        B3 --> B4[Match against DB persons]
        B4 --> B5[Update Redis cache]
    end

    subgraph "Personality Adapter"
        E --> PA1[Build dynamic system prompt]
        PA1 --> PA2[Include personality_config]
        PA1 --> PA3[Include top 20 facts]
    end

    subgraph "Learning Engine"
        H --> L1[LLM fact extraction]
        L1 --> L2[Categorize facts]
        L2 --> L3{Existing fact?}
        L3 -->|yes| L4[Reinforce confidence]
        L3 -->|no| L5[Store new fact]
    end
```

### Key Architectural Decisions

1. **identify_person runs BEFORE classify_intent**: Person context affects how the conversation is handled (personality) but not how intent is classified. Placing it first ensures all downstream nodes have access to person context.

2. **Learning Engine runs AFTER store_context**: Learning is non-blocking and asynchronous. It uses `asyncio.create_task()` to avoid adding latency to the response.

3. **Confidence decay at query time**: Rather than a background cron job, confidence decay is computed when facts are loaded. This simplifies deployment and avoids stale data issues.

4. **Redis 7-day TTL for person context**: Mid-term memory avoids repeated DB lookups for returning users within the same week.

5. **Semantic matching via LLM**: Fact reinforcement uses an LLM call to determine semantic equivalence rather than exact string matching, enabling natural language variations to reinforce the same fact.

## Components and Interfaces

### 1. Person Model (`app/models/person.py`)

SQLAlchemy async model for the `persons` table.

```python
class Person(Base):
    __tablename__ = "persons"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    nicknames: Mapped[dict] = mapped_column(JSON, default=list)
    personality_config: Mapped[dict] = mapped_column(JSON, default=dict)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_interaction: Mapped[datetime | None] = mapped_column(nullable=True)
    total_interactions: Mapped[int] = mapped_column(default=0)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="persons")
    learned_facts: Mapped[list["LearnedFact"]] = relationship(
        "LearnedFact", back_populates="person", cascade="all, delete-orphan"
    )

    # Unique constraint: name per user
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_persons_user_id_name"),)
```

### 2. LearnedFact Model (`app/models/learned_fact.py`)

```python
class FactCategory(str, Enum):
    preference = "preference"
    routine = "routine"
    fact = "fact"
    relation = "relation"

class FactSource(str, Enum):
    explicit = "explicit"
    inferred = "inferred"
    corrected = "corrected"

class LearnedFact(Base):
    __tablename__ = "learned_facts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(default=0.5)
    source: Mapped[str] = mapped_column(String(20), default="inferred")
    learned_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_reinforced: Mapped[datetime | None] = mapped_column(nullable=True)
    reinforcement_count: Mapped[int] = mapped_column(default=1)
    is_sensitive: Mapped[bool] = mapped_column(default=False)

    # Relationships
    person: Mapped["Person"] = relationship("Person", back_populates="learned_facts")
```

### 3. Identity Resolver (`app/core/identity.py`)

Responsible for extracting person names from messages and matching to known persons.

```python
# Name identification regex patterns (Portuguese)
NAME_PATTERNS = [
    r"(?:é|sou|aqui é)\s+(?:o|a)\s+(\w+)",       # "é o João", "sou a Maria"
    r"(?:aqui|aqui é|aqui quem fala é)\s+(\w+)",   # "aqui João"
    r"(?:meu nome é|me chamo)\s+(\w+)",            # "meu nome é João"
]

async def identify_person_node(state: AgentState) -> AgentState:
    """LangGraph node: identify person from message or Redis cache."""
    ...

async def _check_redis_person_cache(user_id: str, conversation_id: str) -> str | None:
    """Check Redis for cached person_id."""
    ...

async def _match_person_by_name(user_id: str, name: str) -> Person | None:
    """Query DB for person matching name or nickname."""
    ...

async def _cache_person_in_redis(user_id: str, conversation_id: str, person_id: str) -> None:
    """Store person_id in Redis with 7-day TTL."""
    ...
```

### 4. Personality Adapter (`app/core/personality.py`)

Builds dynamic system prompts based on identified person's profile.

```python
def build_dynamic_prompt(person: Person, facts: list[LearnedFact]) -> str:
    """Build a personalized system prompt for the identified person."""
    ...

def _format_personality_instructions(config: dict) -> str:
    """Convert personality_config to LLM instructions."""
    ...

def _format_facts_context(person_name: str, facts: list[LearnedFact]) -> str:
    """Format top facts as context for the LLM."""
    ...

def compute_effective_confidence(fact: LearnedFact) -> float:
    """Apply decay to a fact's confidence based on time since last reinforcement."""
    ...
```

### 5. Learning Engine (`app/core/learning.py`)

Extracts facts from conversations asynchronously.

```python
FACT_EXTRACTION_PROMPT = """..."""

async def run_learning_extraction(person_id: str, user_message: str, assistant_response: str) -> None:
    """Extract and store facts from a conversation turn (async, non-blocking)."""
    ...

async def _extract_facts_from_conversation(user_message: str, assistant_response: str) -> list[dict]:
    """Use LLM to extract facts from conversation."""
    ...

async def _store_or_reinforce_fact(person_id: str, extracted_fact: dict) -> None:
    """Store a new fact or reinforce an existing semantically equivalent fact."""
    ...

async def handle_forget_command(person_id: str, message: str) -> str | None:
    """Detect and process forget commands. Returns confirmation message or None."""
    ...
```

### 6. Person API Router (`app/api/persons.py`)

FastAPI router for person management endpoints.

```python
router = APIRouter()

@router.get("/", response_model=list[PersonResponse])
async def list_persons(current_user: User = Depends(get_current_user)): ...

@router.post("/", response_model=PersonResponse, status_code=201)
async def create_person(request: CreatePersonRequest, current_user: User = Depends(get_current_user)): ...

@router.get("/{person_id}", response_model=PersonDetailResponse)
async def get_person(person_id: uuid.UUID, current_user: User = Depends(get_current_user)): ...

@router.put("/{person_id}", response_model=PersonResponse)
async def update_person(person_id: uuid.UUID, request: UpdatePersonRequest, current_user: User = Depends(get_current_user)): ...

@router.delete("/{person_id}", status_code=204)
async def delete_person(person_id: uuid.UUID, current_user: User = Depends(get_current_user)): ...

@router.get("/{person_id}/facts", response_model=list[FactResponse])
async def list_facts(person_id: uuid.UUID, current_user: User = Depends(get_current_user)): ...

@router.delete("/{person_id}/facts/{fact_id}", status_code=204)
async def delete_fact(person_id: uuid.UUID, fact_id: uuid.UUID, current_user: User = Depends(get_current_user)): ...
```

## Data Models

### Pydantic Schemas (API layer)

```python
class PersonalityConfig(BaseModel):
    formality: float = Field(0.5, ge=0.0, le=1.0)
    humor: float = Field(0.5, ge=0.0, le=1.0)
    detail_level: Literal["concise", "normal", "detailed"] = "normal"
    language_style: Literal["informal", "neutral", "formal"] = "neutral"

class CreatePersonRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    nicknames: list[str] = []
    personality_config: PersonalityConfig = PersonalityConfig()
    preferences: dict = {}

class UpdatePersonRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    nicknames: list[str] | None = None
    personality_config: PersonalityConfig | None = None
    preferences: dict | None = None

class PersonResponse(BaseModel):
    id: uuid.UUID
    name: str
    nicknames: list[str]
    personality_config: PersonalityConfig
    preferences: dict
    created_at: datetime
    last_interaction: datetime | None
    total_interactions: int

class PersonDetailResponse(PersonResponse):
    learned_facts: list[FactResponse]

class FactResponse(BaseModel):
    id: uuid.UUID
    category: str
    content: str
    confidence: float
    source: str
    learned_at: datetime
    last_reinforced: datetime | None
    reinforcement_count: int
    is_sensitive: bool

class ExtractedFact(BaseModel):
    category: Literal["preference", "routine", "fact", "relation"]
    content: str
    is_explicit: bool = False
```

### AgentState Extension

The existing `AgentState` TypedDict is extended with person fields:

```python
class AgentState(TypedDict):
    messages: list[dict]
    intent: str | None
    context: dict
    user_id: str
    conversation_id: str
    response: str | None
    # New fields for person identification
    person_id: str | None
    person_name: str | None
```

### Redis Data Structures

**Person cache key**: `person:{user_id}:{conversation_id}`
- Value: `person_id` (string UUID)
- TTL: 7 days (604800 seconds)

**Session key** (existing, extended): `session:{user_id}:{conversation_id}`
- Field `person_id`: cached person UUID for this session

### Confidence Decay Formula

```python
def compute_effective_confidence(fact: LearnedFact) -> float:
    """Compute confidence with time-based decay."""
    base_confidence = fact.confidence
    reference_date = fact.last_reinforced or fact.learned_at
    days_since = (datetime.utcnow() - reference_date).days
    
    if days_since <= 30:
        return base_confidence
    
    decay_periods = (days_since - 30) // 30
    decayed = base_confidence - (decay_periods * 0.05)
    return max(decayed, 0.1)
```

### Fact Extraction LLM Prompt

```python
FACT_EXTRACTION_PROMPT = """Analise a conversa abaixo e extraia fatos sobre a pessoa.

Retorne APENAS um JSON array com os fatos extraídos. Se não houver fatos novos, retorne [].

Cada fato deve ter:
- "category": "preference" | "routine" | "fact" | "relation"  
- "content": descrição concisa do fato em português
- "is_explicit": true se a pessoa declarou diretamente, false se inferido

Exemplos de fatos:
- Preferência: "Gosta de café sem açúcar"
- Rotina: "Acorda às 6:30 nos dias de semana"
- Fato: "Trabalha com programação"
- Relação: "Pedro é seu filho"

NÃO extraia:
- Comandos IoT (ligar luz, etc)
- Perguntas feitas à Athena
- Informações genéricas não pessoais

Conversa:
Usuário: {user_message}
Athena: {assistant_response}

JSON:"""
```

### Forget Command Detection

```python
FORGET_PATTERNS = [
    r"esquec[ea]\s+(isso|o que eu disse|o último)",
    r"apague?\s+(isso|o que eu disse|o último)",
    r"esquec[ea]\s+que\s+(.+)",
    r"apague?\s+que\s+(.+)",
    r"não\s+lembr[ea]\s+(disso|isso)",
]
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Name Uniqueness Constraint

*For any* User_Account and any person name, attempting to create two Person records with the same name (case-insensitive) within the same account SHALL result in the second creation failing with a conflict error, while the first record remains unchanged.

**Validates: Requirements 1.3, 3.7**

### Property 2: Creation Defaults Consistency

*For any* valid Person or LearnedFact creation input, the resulting record SHALL have all default fields set correctly: Person gets personality_config={}, preferences={}, total_interactions=0; inferred LearnedFact gets confidence=0.5, source=inferred, reinforcement_count=1, is_sensitive=false; explicit LearnedFact gets confidence=0.9, source=explicit.

**Validates: Requirements 1.4, 2.3, 8.3, 8.4**

### Property 3: Cascade Delete Integrity

*For any* Person record with N associated LearnedFact records, deleting the Person SHALL result in all N associated LearnedFact records also being deleted, and the total count of LearnedFacts in the database SHALL decrease by exactly N.

**Validates: Requirements 2.2, 3.5**

### Property 4: Person List Isolation

*For any* two distinct User_Accounts each with their own set of Person records, listing persons for one account SHALL return only persons belonging to that account and never persons from the other account. Attempting to access a person from the other account by ID SHALL return 404.

**Validates: Requirements 3.1, 3.6**

### Property 5: Person Update Round-Trip

*For any* existing Person record and any valid update payload, applying the update and then retrieving the Person SHALL return a record where all updated fields match the update payload and all non-updated fields remain unchanged.

**Validates: Requirements 3.4**

### Property 6: Facts Ordered by Effective Confidence

*For any* Person with N LearnedFacts (N > 1), listing facts for that person SHALL return them in descending order of effective confidence (with decay applied), such that for every adjacent pair (fact_i, fact_i+1) in the result, effective_confidence(fact_i) >= effective_confidence(fact_i+1).

**Validates: Requirements 4.1**

### Property 7: Cross-Person Fact Access Denied

*For any* LearnedFact belonging to Person A, attempting to delete that fact via Person B's endpoint SHALL return 404, and the fact SHALL remain in the database unchanged.

**Validates: Requirements 4.3**

### Property 8: Name Pattern Extraction

*For any* valid person name and any supported identification pattern template (e.g., "é o {name}", "aqui é a {name}", "sou o {name}"), applying the name extraction function to the formatted message SHALL return the original name.

**Validates: Requirements 5.1**

### Property 9: Name Matching Correctness

*For any* set of Person records belonging to a User_Account, and any name that exactly matches (case-insensitive) a Person.name or an entry in Person.nicknames, the Identity_Resolver SHALL return the correct person_id. For any name that does NOT match any Person.name or nickname, the Identity_Resolver SHALL return None and not create a new Person.

**Validates: Requirements 5.2, 5.3, 5.4**

### Property 10: Interaction Counter Invariant

*For any* Person with initial total_interactions = N, after K successful identifications, the Person's total_interactions SHALL equal N + K, and last_interaction SHALL be no earlier than the timestamp of the most recent identification.

**Validates: Requirements 5.5**

### Property 11: Dynamic Prompt Composition

*For any* Person with a non-empty personality_config and M LearnedFacts (S sensitive, M-S non-sensitive), the dynamic prompt SHALL contain instructions derived from the personality_config, SHALL include at most min(20, M-S) non-sensitive facts, SHALL include zero sensitive facts, and SHALL include the wake_response from preferences when present.

**Validates: Requirements 6.1, 6.2, 6.4**

### Property 12: Personality Config to Prompt Mapping

*For any* valid PersonalityConfig, the generated prompt instructions SHALL reflect the config: formality < 0.5 produces informal tone instructions, formality >= 0.5 produces formal; humor > 0.5 produces humor instructions, humor <= 0.5 does not; and all config values SHALL be within their valid ranges (formality and humor in [0.0, 1.0], detail_level in {concise, normal, detailed}).

**Validates: Requirements 7.1, 7.2, 7.3**

### Property 13: Confidence Decay Formula

*For any* LearnedFact with base confidence C and days since last reinforcement D, the effective confidence SHALL equal C when D <= 30, SHALL equal max(C - floor((D-30)/30) * 0.05, 0.1) when D > 30, and SHALL never be less than 0.1 regardless of the values of C and D.

**Validates: Requirements 10.1, 10.2**

### Property 14: Fact Reinforcement

*For any* existing LearnedFact with confidence C (where C < 1.0), reinforcing it SHALL result in confidence = min(C + 0.1, 1.0), reinforcement_count incremented by 1, and last_reinforced updated to a timestamp no earlier than the moment of reinforcement.

**Validates: Requirements 9.1, 9.2**

### Property 15: Generic Forget Deletes Most Recent

*For any* Person with N LearnedFacts (N >= 1), issuing a generic forget command SHALL delete exactly the most recently learned fact (by learned_at timestamp), leaving the remaining N-1 facts unchanged.

**Validates: Requirements 11.1**

## Error Handling

| Scenario | Response | HTTP Code |
|----------|----------|-----------|
| Person not found (wrong ID or wrong owner) | `{"detail": "Person not found"}` | 404 |
| Duplicate person name | `{"detail": "A person with this name already exists"}` | 409 |
| Fact not found | `{"detail": "Fact not found"}` | 404 |
| Invalid personality_config values | Pydantic validation error | 422 |
| Identity_Resolver fails (regex error, DB error) | Log warning, continue without person identification | — |
| Learning Engine fails (LLM error, DB error) | Log error, do not crash response pipeline | — |
| Redis unavailable for person cache | Fall back to DB lookup, log warning | — |
| Forget command with no matching fact | Athena responds: "Não encontrei nenhuma informação para esquecer." | 200 |
| LLM fact extraction returns invalid JSON | Log error, discard extraction for this turn | — |

### Error Recovery Principles

1. **Non-blocking failures**: Identity resolution and learning extraction failures NEVER block the main response pipeline. They log and degrade gracefully.
2. **Cache miss tolerance**: If Redis is down, the system falls through to PostgreSQL for person lookup.
3. **Validation at boundaries**: Pydantic schemas validate all API inputs; invalid data is rejected before reaching the database.

## Testing Strategy

### Unit Tests (example-based)

- Default prompt when no person is identified (Req 6.3)
- Detail level enum mapping (Req 7.4, 7.5)
- Forget command confirmation messages (Req 11.3, 11.4)
- Redis cache hit/miss behavior (Req 12.1-12.3)
- Graph structure validation (Req 13.1)

### Property-Based Tests

Property-based testing is appropriate for this feature because it contains significant pure logic:
- Data model validation and constraint checking
- Confidence decay computations (pure math)
- Name pattern extraction (regex)
- Prompt construction (string building from structured inputs)
- Sorting and filtering invariants

**Library**: [Hypothesis](https://hypothesis.readthedocs.io/) (Python PBT library)
**Configuration**: Minimum 100 iterations per property test
**Tag format**: `# Feature: athena-memory, Property {N}: {title}`

Each of the 15 correctness properties above will be implemented as a single property-based test using Hypothesis with custom strategies for generating:
- Random person names (unicode strings, 1-100 chars)
- Random PersonalityConfig values (floats in range, enum values)
- Random LearnedFact lists with varied confidences, dates, and categories
- Random identification patterns with embedded names
- Random time deltas for decay testing

### Integration Tests

- LLM-based semantic fact matching (Req 9.3)
- Full pipeline flow: message → identify → respond → learn (Req 13.3, 13.4)
- Learning Engine async execution (Req 8.5)
- Specific forget command with LLM matching (Req 11.2)
- Redis person cache lifecycle (Req 12.1-12.3)

