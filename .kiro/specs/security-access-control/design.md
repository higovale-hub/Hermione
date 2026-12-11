# Design Document: Security & Access Control

## Overview

This design implements a comprehensive security hardening layer for the Athena/Hermione backend. The system transitions from an open-registration, single-token-type architecture to a closed, role-based access control system with production-grade security measures.

**Key architectural decisions:**

1. **Single-owner model**: The system enforces exactly one `owner` user via a database-level constraint and migration. This simplifies authorization checks and matches the personal-assistant nature of Athena.
2. **JWT with graceful upgrade**: Existing tokens without `role` claims remain valid — the middleware falls back to a DB lookup. New tokens include the `role` claim for fast authorization.
3. **Redis-backed rate limiting**: Leverages the existing Redis infrastructure for atomic, distributed request counting with sliding/fixed windows.
4. **Middleware composition**: Security concerns (headers, CORS, rate limiting, authorization) are implemented as independent FastAPI middleware/dependencies that compose cleanly.

## Architecture

```mermaid
graph TB
    subgraph "Client Layer"
        WEB[Web UI]
        ALEXA[Alexa Skill]
    end

    subgraph "Security Layer"
        CORS[CORS Middleware]
        HEADERS[Security Headers Middleware]
        RATE[Rate Limiter]
        AUTH[Auth Middleware]
        AUTHZ[Authorization Dependencies]
    end

    subgraph "Application Layer"
        LOGIN[POST /login]
        REGISTER[POST /register]
        CONVO[POST /alexa/conversation]
        SMART[POST /smarthome/*]
        ADMIN[Admin Endpoints]
        REFRESH[POST /auth/refresh]
    end

    subgraph "Data Layer"
        DB[(PostgreSQL)]
        REDIS[(Redis)]
    end

    WEB --> CORS
    ALEXA --> CORS
    CORS --> HEADERS
    HEADERS --> AUTH
    AUTH --> AUTHZ
    AUTHZ --> LOGIN
    AUTHZ --> REGISTER
    AUTHZ --> CONVO
    AUTHZ --> SMART
    AUTHZ --> ADMIN
    AUTHZ --> REFRESH

    RATE --> REDIS
    AUTH --> DB
    AUTHZ --> DB
    LOGIN --> DB
    REFRESH --> DB
    REFRESH --> REDIS
```

### Request Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant MW as Security Middleware
    participant RL as Rate Limiter
    participant EP as Endpoint
    participant DB as Database
    participant R as Redis

    C->>MW: HTTP Request
    MW->>MW: Add Security Headers
    MW->>MW: Validate CORS

    alt /login endpoint
        MW->>RL: Check rate limit
        RL->>R: GET counter for IP
        R-->>RL: count
        alt count >= 5
            RL-->>C: 429 Too Many Requests
        else count < 5
            RL->>R: INCR counter
            RL->>EP: Forward request
            EP->>DB: Validate credentials
            DB-->>EP: User + role
            EP-->>C: JWT (access + refresh)
        end
    end

    alt Protected endpoint
        MW->>MW: Extract Bearer token
        MW->>MW: Verify JWT signature
        MW->>DB: Lookup user role (current)
        alt role authorized
            MW->>EP: Forward with user context
        else role unauthorized
            MW-->>C: 403 Forbidden
        end
    end
```

## Components and Interfaces

### 1. User Role Enum (`app/models/user.py`)

```python
import enum

class UserRole(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    USER = "user"
```

Extends the existing `User` model with a `role` column.

### 2. Configuration Changes (`app/config.py`)

New settings added to the `Settings` class:

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| `registration_enabled` | `bool` | `False` | Controls registration endpoint availability |
| `environment` | `str` | `"development"` | Runtime environment (development/production) |
| `login_rate_limit_max` | `int` | `5` | Max login attempts per window |
| `login_rate_limit_window_minutes` | `int` | `15` | Rate limit window duration |
| `jwt_refresh_expiration_days` | `int` | `7` | Refresh token validity |
| `jwt_access_expiration_minutes` | `int` | `15` | Access token validity (replaces `jwt_expiration_minutes`) |
| `cors_origins_production` | `list[str]` | `[]` | Allowed origins in production |
| `alexa_owner_only` | `bool` | `True` | Require owner role for Alexa |

### 3. Authorization Dependencies (`app/core/authorization.py`)

New module providing FastAPI dependencies:

```python
from fastapi import Depends, HTTPException, status
from app.core.auth import get_current_user
from app.models.user import User, UserRole

async def require_role(allowed_roles: list[UserRole], user: User = Depends(get_current_user)) -> User:
    """Verify user has one of the allowed roles."""
    ...

async def require_owner(user: User = Depends(get_current_user)) -> User:
    """Shortcut: require_role([UserRole.OWNER])."""
    ...
```

### 4. Rate Limiter (`app/core/rate_limiter.py`)

Redis-backed rate limiter using fixed-window algorithm:

```python
class RateLimiter:
    def __init__(self, redis_url: str, max_requests: int, window_seconds: int): ...
    async def is_allowed(self, key: str) -> tuple[bool, int]: ...
    async def check_rate_limit(self, request: Request) -> None: ...
```

### 5. Security Headers Middleware (`app/core/security_headers.py`)

ASGI middleware injecting headers into every response:

```python
class SecurityHeadersMiddleware:
    async def __call__(self, scope, receive, send): ...
```

Headers applied: `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`.

### 6. Refresh Token Model (`app/models/refresh_token.py`)

```python
class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    
    id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]  # FK to users.id
    token_hash: Mapped[str]     # SHA-256 hash of token
    expires_at: Mapped[datetime]
    is_revoked: Mapped[bool]
    created_at: Mapped[datetime]
```

### 7. Security Logger (`app/core/security_logger.py`)

Structured security event logging:

```python
class SecurityLogger:
    def log_unauthorized_access(self, ip: str, endpoint: str, user_id: str | None, event_type: str): ...
    def log_rate_limit(self, ip: str, endpoint: str, request_count: int): ...
    def redact_token(self, token: str) -> str: ...
```

### 8. Alexa Security Layer (changes to `app/core/alexa_auth.py`)

Enhanced token resolution that validates owner role:

```python
async def validate_alexa_request(access_token: str | None, skill_id: str | None, db: AsyncSession) -> User:
    """Validate Alexa request: verify skill_id, resolve token, enforce owner role."""
    ...
```

## Data Models

### User Model (modified)

```python
class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=UserRole.USER.value)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now(), nullable=False)
```

### RefreshToken Model (new)

```python
class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    is_revoked: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)

    user: Mapped["User"] = relationship("User", back_populates="refresh_tokens")
```

### Alembic Migration: `add_role_column_and_refresh_tokens`

```python
def upgrade():
    # Step 1: Add role column with default (non-locking on PostgreSQL)
    op.add_column('users', sa.Column('role', sa.String(20), nullable=False, server_default='user'))
    
    # Step 2: Promote first user to owner
    op.execute("""
        UPDATE users SET role = 'owner' 
        WHERE id = (SELECT id FROM users ORDER BY created_at ASC LIMIT 1)
    """)
    
    # Step 3: Create refresh_tokens table
    op.create_table('refresh_tokens',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('user_id', sa.UUID(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('is_revoked', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index('ix_refresh_tokens_user_id', 'refresh_tokens', ['user_id'])
    op.create_index('ix_refresh_tokens_token_hash', 'refresh_tokens', ['token_hash'])
```

### JWT Payload Structure (updated)

```json
{
  "user_id": "uuid-string",
  "email": "user@example.com",
  "role": "owner",
  "exp": 1700000000,
  "type": "access"
}
```

### Refresh Token Payload

```json
{
  "user_id": "uuid-string",
  "token_id": "uuid-string",
  "exp": 1700604800,
  "type": "refresh"
}
```

### Rate Limit Redis Key Structure

```
rate_limit:login:{ip_address} -> integer counter
TTL: 900 seconds (15 minutes)
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Registration flag controls endpoint access

*For any* HTTP request to the registration endpoint and *for any* value of `REGISTRATION_ENABLED`, the registration endpoint SHALL reject with 403 if and only if the flag is not exactly `true`, while the login endpoint SHALL remain unaffected by the flag value.

**Validates: Requirements 1.1, 1.2, 1.4**

### Property 2: New user default role assignment

*For any* valid registration payload processed when registration is enabled, the resulting user record SHALL have `role = "user"`.

**Validates: Requirements 1.3, 2.2**

### Property 3: Role enum validation

*For any* string value attempted as a user role, the system SHALL accept it if and only if it is one of `"owner"`, `"admin"`, or `"user"`.

**Validates: Requirements 2.1, 2.5**

### Property 4: Single-owner invariant

*For any* sequence of role-change operations applied to the user table, the count of users with `role = "owner"` SHALL remain exactly 1 after each operation.

**Validates: Requirements 2.3, 2.4**

### Property 5: JWT role resolution correctness

*For any* valid JWT token (with or without a `role` claim) presented to the authorization middleware, the resolved role SHALL equal the user's current `role` value in the database.

**Validates: Requirements 3.1, 3.2, 4.5**

### Property 6: Role-based access control decision

*For any* user with a given role and *for any* non-empty list of allowed roles, the `require_role` dependency SHALL grant access if and only if the user's current database role is a member of the allowed roles list.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4**

### Property 7: Alexa endpoint owner-only enforcement

*For any* request to any Alexa endpoint (conversation or smart home) carrying a valid JWT token, the endpoint SHALL grant access if and only if the token's associated user has `role = "owner"` in the database.

**Validates: Requirements 5.1, 5.2, 5.4, 5.5**

### Property 8: Alexa Skill ID validation

*For any* request to an Alexa endpoint, the system SHALL accept the request if and only if the `alexa_skill_id` in the request exactly matches the configured `ALEXA_SKILL_ID` value.

**Validates: Requirements 5.7, 5.8**

### Property 9: JWT secret validation in production

*For any* `JWT_SECRET` value, when the environment is `production`, the system SHALL refuse to start if the value is empty, whitespace-only, equals `"change-me-in-production"`, or has fewer than 32 characters.

**Validates: Requirements 6.2, 6.3, 6.5**

### Property 10: JWT secret auto-generation in development

*For any* empty or undefined `JWT_SECRET` value in non-production environments, the system SHALL generate a cryptographically random 256-bit secret and use it consistently for all token operations during the process lifetime.

**Validates: Requirements 6.1, 6.4**

### Property 11: Rate limiter per-IP enforcement with window expiry

*For any* IP address, the rate limiter SHALL allow at most 5 requests to the login endpoint within a fixed 15-minute window, and SHALL reset the counter to zero when the window expires, independently from all other IP addresses.

**Validates: Requirements 7.1, 7.3, 7.4**

### Property 12: Security headers present in all responses

*For any* HTTP response produced by the application (regardless of status code, method, or path), the response SHALL include `Strict-Transport-Security` (max-age ≥ 31536000, includeSubDomains), `X-Content-Type-Options: nosniff`, and `X-Frame-Options: DENY` headers.

**Validates: Requirements 8.3, 8.4, 8.5**

### Property 13: CORS origin filtering in production

*For any* cross-origin request in production mode, the system SHALL include CORS response headers if and only if the request's Origin matches one of the explicitly configured allowed origins.

**Validates: Requirements 8.1**

### Property 14: Refresh token rotation correctness

*For any* valid refresh token presented to the refresh endpoint, the system SHALL issue a new access/refresh token pair and immediately invalidate the previous refresh token such that it cannot be reused. *For any* expired, malformed, or previously-invalidated refresh token, the system SHALL return 401.

**Validates: Requirements 9.1, 9.2, 9.3**

### Property 15: Refresh token storage limit

*For any* user, the system SHALL maintain at most 5 active (non-revoked, non-expired) refresh tokens, revoking the oldest token when a 6th would be created.

**Validates: Requirements 9.5**

### Property 16: Security log completeness and redaction

*For any* security event logged by the system, the log entry SHALL contain source IP, endpoint, ISO 8601 timestamp, event type, and user identifier (if available), and SHALL NOT contain passwords, full tokens (only last 8 characters), email addresses, or full names.

**Validates: Requirements 10.1, 10.2, 4.7**

## Error Handling

### Authentication Errors

| Scenario | HTTP Status | Response Body | Action |
|----------|-------------|---------------|--------|
| Invalid credentials | 401 | `{"detail": "Invalid credentials"}` | Log security event |
| Expired token | 401 | `{"detail": "Invalid or expired token"}` | Log security event |
| Missing Authorization header | 401 | `{"detail": "Not authenticated"}` | — |
| Token with unknown user | 401 | `{"detail": "User not found"}` | Log security event |

### Authorization Errors

| Scenario | HTTP Status | Response Body | Action |
|----------|-------------|---------------|--------|
| Insufficient role | 403 | `{"detail": "Insufficient permissions"}` | Log security event |
| Missing/invalid role in token | 403 | `{"detail": "Role missing or invalid"}` | Log security event |
| Registration disabled | 403 | `{"detail": "Registro desabilitado"}` | — |
| Invalid Alexa Skill ID | 403 | `{"detail": "Invalid skill identifier"}` | Log security event |

### Rate Limiting Errors

| Scenario | HTTP Status | Headers | Response Body |
|----------|-------------|---------|---------------|
| Login rate exceeded | 429 | `Retry-After: <seconds>` | `{"detail": "Too many requests. Try again later."}` |

### Refresh Token Errors

| Scenario | HTTP Status | Response Body | Side Effect |
|----------|-------------|---------------|-------------|
| Expired refresh token | 401 | `{"detail": "Refresh token expired"}` | — |
| Revoked refresh token (theft) | 401 | `{"detail": "Token revoked"}` | Revoke ALL user tokens |
| Malformed refresh token | 401 | `{"detail": "Invalid refresh token"}` | — |

### Startup Validation Errors

| Scenario | Behavior |
|----------|----------|
| Insecure JWT secret in production | Refuse to start, log error, exit code 1 |
| Short JWT secret in production | Refuse to start, log error, exit code 1 |
| Missing JWT secret in production | Refuse to start, log error, exit code 1 |
| Invalid REGISTRATION_ENABLED value | Start with registration disabled, log warning |

### Resilience Patterns

- **Logging failure**: If the security logger cannot write an entry, the request continues processing. The failure is recorded on the next successful write.
- **Redis unavailable**: Rate limiter fails open (allows request) and logs a warning. This prevents a Redis outage from locking out all users.
- **DB role lookup timeout**: If the role lookup exceeds 50ms, the request proceeds with the JWT-embedded role as fallback and logs a warning.

## Testing Strategy

### Property-Based Testing (Hypothesis)

The project already uses [Hypothesis](https://hypothesis.readthedocs.io/) (evidenced by the `.hypothesis/` directory). All correctness properties will be implemented as Hypothesis property-based tests.

**Configuration:**
- Minimum 100 examples per property test (`@settings(max_examples=100)`)
- Each test tagged with: `# Feature: security-access-control, Property N: <title>`
- Test file: `backend/tests/unit/test_security_props.py`

**Properties suitable for PBT:**

| Property | Generator Strategy |
|----------|-------------------|
| P1: Registration flag | `st.text()` for flag values, `st.builds(RegisterRequest)` for payloads |
| P2: Default role | `st.builds(RegisterRequest)` with valid data |
| P3: Role enum | `st.text()` for random strings to validate against enum |
| P4: Single-owner | `st.lists(st.sampled_from(["set_owner", "set_admin", "set_user"]))` for operation sequences |
| P5: JWT role resolution | `st.sampled_from(UserRole)` for roles, `st.booleans()` for include_role_in_token |
| P6: RBAC decision | `st.sampled_from(UserRole)` for user role, `st.lists(st.sampled_from(UserRole), min_size=1)` for allowed |
| P7: Alexa owner-only | `st.sampled_from(UserRole)` for token owner's role |
| P8: Skill ID validation | `st.text()` for skill IDs |
| P9: JWT secret production | `st.text(max_size=50)` for secret values |
| P10: JWT secret dev | `st.from_regex(r'^\s*$')` for empty-ish values |
| P11: Rate limiter | `st.integers(min_value=1, max_value=20)` for request counts, `st.text()` for IPs |
| P12: Security headers | `st.sampled_from(["GET","POST","PUT","DELETE"])` for methods, `st.text()` for paths |
| P13: CORS filtering | `st.text()` for origins |
| P14: Refresh rotation | `st.sampled_from(["valid","expired","revoked","malformed"])` for token states |
| P15: Token limit | `st.integers(min_value=1, max_value=10)` for token creation count |
| P16: Log redaction | `st.text(min_size=1)` for tokens/passwords, `st.emails()` for emails |

### Unit Tests (pytest)

Example-based tests for specific scenarios:

- Registration blocked returns exact Portuguese message
- Migration promotes correct user to owner
- Anonymous Alexa fallback is removed (no `"alexa_anonymous"`)
- Token theft triggers full session revocation
- Startup fails with exact default secret string
- Rate limit 429 includes correct Retry-After value

### Integration Tests

- Full login → token → protected endpoint flow
- Refresh token rotation end-to-end
- Rate limiter with real Redis
- Alembic migration on test database
- Security headers present on error responses (404, 500)

### Test Dependencies

```
hypothesis>=6.100.0
pytest>=8.0
pytest-asyncio>=0.23
httpx>=0.27  # for TestClient async
fakeredis>=2.21  # for rate limiter unit tests
```

