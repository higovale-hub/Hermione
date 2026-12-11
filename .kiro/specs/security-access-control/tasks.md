# Implementation Plan: Security & Access Control

## Overview

This plan implements production-grade security hardening for the Athena/Hermione backend in two phases. Phase 1 covers critical infrastructure (role model, JWT secrets, registration blocking, authorization middleware, rate limiting, security headers). Phase 2 covers reinforcement features (refresh token rotation, Alexa security, security logging). Tasks are ordered by dependency — foundational data models and configuration first, then middleware layers, then endpoint-level enforcement.

## Tasks

- [x] 1. Foundation: Configuration and Data Model Changes
  - [x] 1.1 Extend Settings class with security configuration
    - Add new fields to `backend/app/config.py`: `registration_enabled` (bool, default False), `environment` (str, default "development"), `login_rate_limit_max` (int, default 5), `login_rate_limit_window_minutes` (int, default 15), `jwt_refresh_expiration_days` (int, default 7), `jwt_access_expiration_minutes` (int, default 15), `cors_origins_production` (list[str], default []), `alexa_owner_only` (bool, default True)
    - Rename existing `jwt_expiration_minutes` usage to `jwt_access_expiration_minutes`
    - _Requirements: 1.4, 6.1, 7.1, 8.1_

  - [x] 1.2 Add UserRole enum and role column to User model
    - Create `UserRole(str, enum.Enum)` with values `OWNER`, `ADMIN`, `USER` in `backend/app/models/user.py`
    - Add `role: Mapped[str]` column to the existing User model with default `UserRole.USER.value`
    - Add relationship `refresh_tokens` to User model for future RefreshToken FK
    - _Requirements: 2.1, 2.2_

  - [x] 1.3 Create RefreshToken model
    - Create `backend/app/models/refresh_token.py` with fields: `id` (UUID PK), `user_id` (FK to users.id), `token_hash` (String 64, unique), `expires_at` (DateTime), `is_revoked` (bool, default False), `created_at` (DateTime, server_default now)
    - Register model in `backend/app/models/__init__.py`
    - _Requirements: 9.5_

  - [x] 1.4 Create Alembic migration for role column and refresh_tokens table
    - Generate migration `add_role_column_and_refresh_tokens`
    - Add `role` column to `users` table with `server_default='user'` (non-locking)
    - UPDATE first user by `created_at ASC` to `role='owner'`
    - Create `refresh_tokens` table with indexes on `user_id` and `token_hash`
    - Include downgrade that drops `refresh_tokens` and removes `role` column
    - _Requirements: 2.6, 2.7_

  - [ ]* 1.5 Write property tests for role enum and default role assignment
    - **Property 3: Role enum validation** — verify only "owner", "admin", "user" are accepted
    - **Property 2: New user default role assignment** — verify new users always get role "user"
    - **Validates: Requirements 2.1, 2.2, 2.5**

- [x] 2. JWT Secret Validation and Token Generation
  - [x] 2.1 Implement JWT secret validation on startup
    - Add startup validation logic in `backend/app/config.py` or a new `backend/app/core/startup.py` module
    - In production: refuse to start if JWT_SECRET is empty/whitespace, equals "change-me-in-production", or < 32 chars
    - In non-production: auto-generate 256-bit CSPRNG secret if not set, log warning
    - Use `secrets.token_hex(32)` for generation
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

  - [x] 2.2 Update JWT token generation to include role and token type
    - Modify `backend/app/core/auth.py` to include `role`, `type: "access"`, and use `jwt_access_expiration_minutes` for access token expiry
    - Add function `create_refresh_token(user_id)` that generates a refresh JWT with `type: "refresh"`, `token_id`, and 7-day expiry
    - Store hashed refresh token in database
    - _Requirements: 3.1, 9.1_

  - [ ]* 2.3 Write property tests for JWT secret validation
    - **Property 9: JWT secret validation in production** — random strings must fail if empty/short/default
    - **Property 10: JWT secret auto-generation in development** — empty values must produce a valid 256-bit secret
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**

- [ ] 3. Checkpoint - Ensure foundation tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Authorization Layer
  - [x] 4.1 Create authorization dependencies module
    - Create `backend/app/core/authorization.py`
    - Implement `require_role(allowed_roles: list[UserRole])` as a FastAPI dependency that resolves the user's current role from the database and checks membership in allowed_roles
    - Implement `require_owner()` as shortcut for `require_role([UserRole.OWNER])`
    - Return HTTP 403 with `{"detail": "Insufficient permissions"}` if role check fails
    - Return HTTP 403 with `{"detail": "Role missing or invalid"}` if role is unrecognized
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [x] 4.2 Update auth middleware for graceful JWT role resolution
    - Modify `backend/app/core/auth.py` `get_current_user` to handle tokens with and without `role` claim
    - If `role` claim present: still verify against DB for freshness
    - If `role` claim absent: perform DB lookup by `user_id`, reject with 401 if user not found
    - Implement 50ms timeout for DB role lookup with fallback to JWT role
    - _Requirements: 3.2, 3.3, 3.4, 4.5, 4.6_

  - [x] 4.3 Enforce single-owner invariant
    - Add validation logic (either in authorization module or a dedicated service) that rejects role-change operations violating the single-owner constraint
    - On any attempt to set a second owner or remove the only owner, return error indicating constraint violation
    - _Requirements: 2.3, 2.4_

  - [ ]* 4.4 Write property tests for authorization decisions
    - **Property 5: JWT role resolution correctness** — resolved role must equal DB role regardless of token claim presence
    - **Property 6: Role-based access control decision** — require_role grants access iff user's DB role is in allowed list
    - **Property 4: Single-owner invariant** — count of owners must remain exactly 1 after any operation sequence
    - **Validates: Requirements 2.3, 2.4, 3.1, 3.2, 4.1, 4.2, 4.3, 4.5**

- [x] 5. Registration and Rate Limiting
  - [x] 5.1 Implement registration blocking
    - Modify `backend/app/api/auth.py` register endpoint to check `settings.registration_enabled`
    - If flag is not exactly `true`: return HTTP 403 with `{"detail": "Registro desabilitado"}` immediately without validating payload
    - If flag is `true`: proceed with registration, assign default role `user`
    - Handle invalid flag values by treating as `false` and logging warning
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

  - [x] 5.2 Create Redis-backed rate limiter
    - Create `backend/app/core/rate_limiter.py` with `RateLimiter` class
    - Implement fixed-window algorithm using Redis INCR + EXPIRE (atomic via Lua script or pipeline)
    - Key pattern: `rate_limit:login:{ip_address}` with TTL = window_seconds
    - `is_allowed(key)` returns (bool, remaining_seconds)
    - `check_rate_limit(request)` raises HTTPException 429 with `Retry-After` header if exceeded
    - Fail-open on Redis unavailability (log warning, allow request)
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

  - [x] 5.3 Wire rate limiter to login endpoint
    - Add rate limiter as a FastAPI dependency on `POST /login` in `backend/app/api/auth.py`
    - Extract client IP from request (consider X-Forwarded-For behind proxy)
    - _Requirements: 7.1, 7.2_

  - [ ]* 5.4 Write property tests for registration and rate limiting
    - **Property 1: Registration flag controls endpoint access** — registration rejects iff flag is not "true"; login unaffected
    - **Property 11: Rate limiter per-IP enforcement with window expiry** — max 5 requests per 15-min window per IP, independent IPs, counter resets after window
    - **Validates: Requirements 1.1, 1.2, 1.4, 7.1, 7.3, 7.4**

- [x] 6. Security Headers and CORS
  - [x] 6.1 Create security headers middleware
    - Create `backend/app/core/security_headers.py` with ASGI middleware class
    - Inject on every response: `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`
    - Must apply to all responses including error responses (4xx, 5xx)
    - _Requirements: 8.3, 8.4, 8.5_

  - [x] 6.2 Configure environment-aware CORS
    - Modify `backend/app/main.py` CORS configuration
    - Production: use `cors_origins_production` setting, reject unlisted origins
    - Non-production: allow all origins (`["*"]`) for development ease
    - _Requirements: 8.1, 8.2_

  - [x] 6.3 Register middleware in application startup
    - Update `backend/app/main.py` to add `SecurityHeadersMiddleware` to the ASGI stack
    - Ensure middleware order: SecurityHeaders → CORS → Auth (outermost first)
    - Add JWT secret validation call on startup (lifespan event)
    - _Requirements: 8.3, 8.4, 8.5, 6.2_

  - [ ]* 6.4 Write property tests for security headers and CORS
    - **Property 12: Security headers present in all responses** — all 3 headers present regardless of method/path/status
    - **Property 13: CORS origin filtering in production** — CORS headers present iff origin is configured
    - **Validates: Requirements 8.1, 8.3, 8.4, 8.5**

- [ ] 7. Checkpoint - Ensure Phase 1 tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Refresh Token Rotation
  - [x] 8.1 Implement refresh token endpoint
    - Create `POST /auth/refresh` endpoint in `backend/app/api/auth.py`
    - Validate incoming refresh token: verify JWT signature, check `type == "refresh"`, lookup token_hash in DB
    - If valid: issue new access + refresh token pair, revoke old refresh token (set `is_revoked = True`)
    - If expired/malformed: return 401
    - If already revoked (theft detection): revoke ALL user's tokens, return 401
    - _Requirements: 9.1, 9.2, 9.3, 9.4_

  - [x] 8.2 Implement refresh token storage limit
    - When creating a new refresh token, count user's active (non-revoked, non-expired) tokens
    - If count >= 5: revoke the oldest active token before inserting the new one
    - _Requirements: 9.5_

  - [x] 8.3 Update login endpoint to issue token pair
    - Modify `POST /login` to return both `access_token` and `refresh_token` in response body
    - Access token: 15-minute expiry with `type: "access"`
    - Refresh token: 7-day expiry with `type: "refresh"`
    - _Requirements: 9.1_

  - [ ]* 8.4 Write property tests for refresh token rotation
    - **Property 14: Refresh token rotation correctness** — valid refresh yields new pair + old is invalidated; expired/revoked/malformed yields 401
    - **Property 15: Refresh token storage limit** — max 5 active tokens per user, oldest revoked on overflow
    - **Validates: Requirements 9.1, 9.2, 9.3, 9.5**

- [x] 9. Alexa Skill Security
  - [x] 9.1 Implement Alexa Skill ID validation
    - Modify `backend/app/core/alexa_auth.py` to validate `alexa_skill_id` from request matches configured `ALEXA_SKILL_ID`
    - Reject with HTTP 403 `{"detail": "Invalid skill identifier"}` if mismatch
    - Validate Skill ID BEFORE performing token validation
    - _Requirements: 5.7, 5.8_

  - [x] 9.2 Enforce owner-only access on Alexa endpoints
    - Update `backend/app/core/alexa_auth.py` `validate_alexa_request` to resolve token → user → verify `role == "owner"`
    - Remove any anonymous/fallback processing path
    - Reject non-owner with HTTP 401 Unauthorized
    - For Custom Skill non-owner: return spoken error response indicating unauthorized access
    - Apply to both Alexa_Conversation_Endpoint and Smart_Home_Endpoint
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6_

  - [ ]* 9.3 Write property tests for Alexa security
    - **Property 7: Alexa endpoint owner-only enforcement** — access granted iff user role is "owner"
    - **Property 8: Alexa Skill ID validation** — request accepted iff skill_id matches configured value
    - **Validates: Requirements 5.1, 5.2, 5.4, 5.5, 5.7, 5.8**

- [x] 10. Security Logging
  - [x] 10.1 Create security logger module
    - Create `backend/app/core/security_logger.py` with `SecurityLogger` class
    - Implement `log_unauthorized_access(ip, endpoint, user_id, event_type)` — structured log with ISO 8601 timestamp
    - Implement `log_rate_limit(ip, endpoint, request_count)` — log rate limit events
    - Implement `redact_token(token) -> str` — show only last 8 chars
    - Ensure NO passwords, full tokens, email addresses, or full names appear in log entries
    - If logging fails: continue request processing, record failure on next successful write
    - _Requirements: 10.1, 10.2, 10.3, 10.4_

  - [x] 10.2 Integrate security logger into authorization and rate limiter
    - Add security logger calls in `backend/app/core/authorization.py` on access denied
    - Add security logger calls in `backend/app/core/rate_limiter.py` on rate limit triggered
    - Add security logger calls in `backend/app/core/auth.py` on authentication failures
    - _Requirements: 4.7, 10.1, 10.3_

  - [ ]* 10.3 Write property tests for security logging
    - **Property 16: Security log completeness and redaction** — log entries contain required fields (IP, endpoint, timestamp, event_type) and never contain passwords, full tokens, emails, or names
    - **Validates: Requirements 10.1, 10.2, 4.7**

- [x] 11. Integration Wiring and Final Validation
  - [x] 11.1 Apply authorization dependencies to all protected routes
    - Add `require_owner` dependency to admin-level endpoints
    - Add `require_role(["owner", "admin"])` to elevated endpoints as appropriate
    - Ensure public endpoints (login, health) remain unprotected
    - Verify Alexa endpoints use the updated `validate_alexa_request`
    - _Requirements: 4.1, 4.2, 5.1, 5.4_

  - [x] 11.2 Update existing tests and fixtures for new auth flow
    - Update `backend/tests/conftest.py` with fixtures that create users with roles
    - Add fixtures for generating access and refresh tokens
    - Add `fakeredis` fixture for rate limiter tests
    - Ensure existing test suite passes with new middleware in place
    - _Requirements: 3.4, 9.1_

  - [ ]* 11.3 Write integration tests for full security flow
    - Test: login → receive token pair → access protected endpoint → refresh token → access again
    - Test: rate limiter blocks 6th login attempt within 15 minutes
    - Test: security headers present on 404 and 500 responses
    - Test: registration blocked returns "Registro desabilitado"
    - Test: revoked refresh token triggers full session invalidation
    - _Requirements: 1.1, 7.1, 8.3, 9.2, 9.4_

- [ ] 12. Final Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation between phases
- Property tests validate universal correctness properties from the design document
- Unit tests validate specific examples and edge cases
- Phase 1 (Tasks 1-7): Critical security infrastructure, deploy-ready
- Phase 2 (Tasks 8-12): Reinforcement features (refresh tokens, Alexa security, logging)
- The project uses `hypothesis` for property-based testing (`.hypothesis/` directory exists)
- Test file for properties: `backend/tests/unit/test_security_props.py`
- Use `fakeredis` for rate limiter unit tests to avoid Redis dependency in CI

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3"] },
    { "id": 1, "tasks": ["1.4", "1.5"] },
    { "id": 2, "tasks": ["2.1", "2.2"] },
    { "id": 3, "tasks": ["2.3", "4.1", "4.2"] },
    { "id": 4, "tasks": ["4.3", "5.1", "5.2", "6.1", "6.2"] },
    { "id": 5, "tasks": ["4.4", "5.3", "6.3"] },
    { "id": 6, "tasks": ["5.4", "6.4"] },
    { "id": 7, "tasks": ["8.1", "8.2", "8.3", "9.1", "10.1"] },
    { "id": 8, "tasks": ["8.4", "9.2", "10.2"] },
    { "id": 9, "tasks": ["9.3", "10.3", "11.1", "11.2"] },
    { "id": 10, "tasks": ["11.3"] }
  ]
}
```
