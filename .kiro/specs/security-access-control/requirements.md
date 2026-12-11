# Requirements Document

## Introduction

This document defines the security hardening requirements for the Athena project. The system must disable public registration, implement a role-based access control system with owner/admin/user hierarchy, enforce authorization on all sensitive endpoints including the Alexa Skill integration, and apply production-grade security measures such as rate limiting, token rotation, and secure JWT handling. The goal is to prepare Athena for production deployment and Alexa Skill publication while maintaining zero downtime and backward compatibility.

## Glossary

- **Athena_Backend**: The FastAPI-based backend application serving REST APIs and Alexa Skill endpoints
- **Registration_Endpoint**: The `POST /register` HTTP endpoint used to create new user accounts
- **Login_Endpoint**: The `POST /login` HTTP endpoint used to authenticate existing users
- **User_Model**: The SQLAlchemy ORM model representing a user record in the database
- **Role**: A string field on the User_Model with allowed values: `owner`, `admin`, `user`
- **Owner**: The single user with full administrative privileges over the system
- **Admin**: A user with elevated privileges but below owner (for future expansion)
- **JWT**: JSON Web Token used for stateless authentication between client and server
- **Access_Token**: A short-lived JWT (15 minutes) used to authenticate API requests
- **Refresh_Token**: A long-lived token (7 days) used to obtain new Access_Tokens without re-login
- **Rate_Limiter**: A middleware component that restricts request frequency per IP address
- **Authorization_Middleware**: FastAPI dependencies that validate user role before granting access to endpoints
- **Alexa_Conversation_Endpoint**: The `/alexa/conversation` endpoint that processes Alexa Skill requests
- **Smart_Home_Endpoint**: The Alexa Smart Home Skill endpoint that handles device control requests
- **Alexa_Skill_ID**: The unique Amazon identifier (`amzn1.ask.skill.xxxxx`) for the registered Alexa Skill
- **CORS**: Cross-Origin Resource Sharing headers that control which domains can access the API
- **Security_Headers**: HTTP response headers (HSTS, X-Content-Type-Options, X-Frame-Options) that harden the application against common attacks

## Requirements

### Requirement 1: Block Public Registration

**User Story:** As the system owner, I want public registration to be disabled, so that unauthorized users cannot create accounts on my private system.

#### Acceptance Criteria

1. WHILE the `REGISTRATION_ENABLED` configuration flag is set to `false`, WHEN a client sends a registration request, THE Registration_Endpoint SHALL reject the request with HTTP 403 Forbidden and a JSON response body containing the message "Registro desabilitado", without processing or validating the request payload.
2. WHILE the `REGISTRATION_ENABLED` configuration flag is set to `false`, THE Login_Endpoint SHALL continue to authenticate existing users with valid credentials, subject only to existing rate limiting and security policies.
3. WHILE the `REGISTRATION_ENABLED` configuration flag is set to `true`, WHEN a client sends a valid registration request, THE Registration_Endpoint SHALL create a new user account with the default Role of `user`.
4. THE Athena_Backend SHALL default the `REGISTRATION_ENABLED` flag to `false` when the variable is not explicitly configured or when its value is not exactly `true`.
5. IF the `REGISTRATION_ENABLED` flag contains a value other than `true` or `false`, THEN THE Athena_Backend SHALL treat the flag as `false` and log a warning indicating an invalid configuration value.

### Requirement 2: Role-Based User Model

**User Story:** As the system owner, I want users to have assigned roles, so that I can control access levels throughout the system.

#### Acceptance Criteria

1. THE User_Model SHALL include a `role` field with allowed values restricted to the enum: `owner`, `admin`, `user`
2. THE User_Model SHALL default the `role` field to `user` for newly created accounts
3. THE Athena_Backend SHALL enforce that exactly one user has the Role `owner` at any time
4. IF a role-change operation would result in zero owners or more than one owner, THEN THE Athena_Backend SHALL reject the operation and return an error message indicating the single-owner constraint violation
5. IF a request attempts to set the `role` field to a value not in the enum (`owner`, `admin`, `user`), THEN THE Athena_Backend SHALL reject the request and return an error message indicating an invalid role value
6. WHEN the Alembic migration executes, THE Athena_Backend SHALL assign the Role `owner` to the first user record ordered by `created_at` ascending
7. WHEN the Alembic migration executes on an existing database, THE Athena_Backend SHALL complete the migration using non-locking schema changes so that API requests continue to be served during the migration

### Requirement 3: JWT Role Integration

**User Story:** As the system owner, I want the JWT token to include the user's role, so that authorization can be verified without additional database lookups.

#### Acceptance Criteria

1. WHEN a user authenticates successfully, THE Athena_Backend SHALL include a `role` claim in the generated JWT payload containing the user's current role value as stored in the database (one of: `owner`, `admin`, `user`)
2. WHEN a JWT token without a `role` claim is received, THE Authorization_Middleware SHALL retrieve the user's role from the database using the `user_id` claim and continue processing the request with the retrieved role applied to authorization checks
3. IF the Authorization_Middleware receives a JWT token without a `role` claim and the database lookup fails or the user is not found, THEN THE Authorization_Middleware SHALL reject the request with an HTTP 401 Unauthorized response
4. THE Athena_Backend SHALL accept and successfully authenticate existing JWT tokens that lack the `role` claim, provided the token signature is valid and the `user_id` and `email` claims are present

### Requirement 4: Authorization Middleware

**User Story:** As the system owner, I want role-based authorization on sensitive endpoints, so that only authorized users can perform administrative actions.

#### Acceptance Criteria

1. THE Authorization_Middleware SHALL provide a `require_owner` dependency implemented as a shortcut equivalent to `require_role(["owner"])`, granting access only to users with Role `owner`
2. THE Authorization_Middleware SHALL provide a `require_role(roles)` dependency that accepts a non-empty list of allowed roles and grants access only to users whose Role is present in that list
3. WHEN a user without the required Role accesses a protected endpoint, THE Authorization_Middleware SHALL return HTTP 403 Forbidden with a JSON response body containing a `detail` field with a message indicating insufficient permissions
4. IF the authenticated token does not contain a role claim or contains an unrecognized role value, THEN THE Authorization_Middleware SHALL deny access and return HTTP 403 Forbidden with a JSON response body containing a `detail` field indicating the role is missing or invalid
5. THE Authorization_Middleware SHALL resolve the user's current role from the database on each protected request rather than relying solely on the role encoded in the token, ensuring revoked or changed roles take effect within the same request
6. THE Authorization_Middleware SHALL complete role verification, including the database role lookup, in under 50 milliseconds measured from dependency invocation to access decision
7. WHEN an unauthorized access attempt is detected, THE Authorization_Middleware SHALL log the attempt including the user identifier, requested endpoint path, and UTC timestamp, excluding authentication tokens and passwords from the log entry

### Requirement 5: Alexa Skill Security

**User Story:** As the system owner, I want the Alexa Skill to be restricted to the owner account only, so that no unauthorized Alexa users can interact with my system.

#### Acceptance Criteria

1. WHEN a request arrives at the Alexa_Conversation_Endpoint, THE Athena_Backend SHALL validate that the Account Linking token belongs to a user with Role `owner` before processing the request
2. IF a request arrives at the Alexa_Conversation_Endpoint without a valid owner token, THEN THE Athena_Backend SHALL reject the request with HTTP 401 Unauthorized and not process the message
3. WHEN a request arrives at the Alexa_Conversation_Endpoint without any authentication token, THE Athena_Backend SHALL reject the request with HTTP 401 Unauthorized without falling back to anonymous processing
4. WHEN a request arrives at the Smart_Home_Endpoint, THE Athena_Backend SHALL verify that the Account Linking token belongs to a user with Role `owner`
5. IF a non-owner user attempts to use the Smart_Home_Endpoint, THEN THE Athena_Backend SHALL reject the request with HTTP 401 Unauthorized
6. IF a non-owner user attempts to use the Alexa Skill via the Custom Skill, THEN THE Athena_Backend SHALL return a spoken response indicating unauthorized access and that the skill is private
7. WHEN a request arrives at any Alexa endpoint, THE Athena_Backend SHALL validate that the `alexa_skill_id` in the request matches the configured Alexa_Skill_ID before performing token validation
8. IF a request contains an invalid or mismatched Alexa_Skill_ID, THEN THE Athena_Backend SHALL reject the request with HTTP 403 Forbidden

### Requirement 6: JWT Secret Security

**User Story:** As the system owner, I want the JWT secret to be cryptographically secure, so that tokens cannot be forged by attackers.

#### Acceptance Criteria

1. WHEN the `JWT_SECRET` environment variable is not defined or is empty (null, empty string, or whitespace-only), THE Athena_Backend SHALL auto-generate a cryptographically secure random secret of 256 bits using the operating system's CSPRNG and log a warning message indicating that a transient secret was generated
2. WHILE the environment is set to `production`, IF the `JWT_SECRET` value equals `"change-me-in-production"`, THEN THE Athena_Backend SHALL refuse to start and log an error message indicating an insecure secret
3. WHILE the environment is set to `production`, IF the `JWT_SECRET` value is shorter than 32 characters, THEN THE Athena_Backend SHALL refuse to start and log an error message indicating insufficient secret length
4. THE Athena_Backend SHALL use the configured or generated JWT secret for all token signing and verification operations during a single application process lifetime, such that all tokens issued remain verifiable until the process restarts
5. WHILE the environment is set to `production`, IF the `JWT_SECRET` environment variable is not defined or is empty, THEN THE Athena_Backend SHALL refuse to start and log an error message indicating that a persistent secret must be explicitly configured

### Requirement 7: Rate Limiting on Login

**User Story:** As the system owner, I want login attempts to be rate-limited, so that brute force attacks are mitigated.

#### Acceptance Criteria

1. THE Rate_Limiter SHALL restrict the Login_Endpoint to a maximum of 5 requests per IP address within a fixed 15-minute window, counting all requests regardless of authentication outcome
2. WHEN a client exceeds the rate limit on the Login_Endpoint, THE Rate_Limiter SHALL reject the request before processing authentication logic and return HTTP 429 Too Many Requests with a `Retry-After` header indicating the number of seconds remaining until the current 15-minute window expires
3. THE Rate_Limiter SHALL track attempts independently per IP address without affecting other clients
4. WHEN the 15-minute rate-limit window expires for a given IP address, THE Rate_Limiter SHALL reset that IP's request counter to zero, allowing up to 5 new requests in the next window

### Requirement 8: Production CORS and Security Headers

**User Story:** As the system owner, I want production security headers applied, so that the application is hardened against common web attacks.

#### Acceptance Criteria

1. WHILE the environment is set to `production`, THE Athena_Backend SHALL restrict CORS allowed origins to explicitly configured domain values only and SHALL reject cross-origin requests from non-configured origins by omitting CORS response headers, causing the browser to block the request
2. WHILE the environment is not set to `production`, THE Athena_Backend SHALL allow CORS requests from any origin to facilitate development and testing
3. THE Athena_Backend SHALL include the `Strict-Transport-Security` header with a minimum `max-age` of 31536000 seconds and the `includeSubDomains` directive in all HTTP responses, including error responses
4. THE Athena_Backend SHALL include the `X-Content-Type-Options: nosniff` header in all HTTP responses, including error responses
5. THE Athena_Backend SHALL include the `X-Frame-Options: DENY` header in all HTTP responses, including error responses

### Requirement 9: Refresh Token Rotation

**User Story:** As the system owner, I want token rotation with short-lived access tokens and long-lived refresh tokens, so that compromised tokens have limited exposure time.

#### Acceptance Criteria

1. WHEN a user authenticates successfully, THE Athena_Backend SHALL issue an Access_Token with a validity of 15 minutes and a Refresh_Token with a validity of 7 days, returning both tokens in the authentication response body
2. WHEN a valid Refresh_Token is presented to the token refresh endpoint, THE Athena_Backend SHALL issue a new Access_Token and a new Refresh_Token within 2 seconds, immediately invalidating the previous Refresh_Token so that it cannot be used again
3. IF an expired, malformed, or previously-invalidated Refresh_Token is presented to the token refresh endpoint, THEN THE Athena_Backend SHALL return HTTP 401 Unauthorized, include no new tokens in the response, and reject subsequent requests until the user completes a full login via the /login endpoint
4. IF a previously-invalidated Refresh_Token is presented (indicating potential token theft), THEN THE Athena_Backend SHALL invalidate all active Refresh_Tokens for the associated user and return HTTP 401 Unauthorized
5. THE Athena_Backend SHALL store Refresh_Tokens as hashed values (not plaintext), associate each token with the issuing user, and retain a maximum of 5 active Refresh_Tokens per user, revoking the oldest token when this limit is exceeded

### Requirement 10: Security Logging

**User Story:** As the system owner, I want security-relevant events logged, so that I can detect and investigate unauthorized access attempts.

#### Acceptance Criteria

1. WHEN an unauthorized access attempt occurs (failed login due to invalid credentials, request with an invalid or expired token, or request denied due to insufficient role), THE Athena_Backend SHALL log the event including: source IP, requested endpoint, ISO 8601 timestamp, event type, and user identifier if present in the request
2. THE Athena_Backend SHALL redact passwords entirely, display no more than the last 8 characters of tokens, and omit personal information (email addresses and full names) from all security log entries
3. WHEN the Rate_Limiter blocks a request, THE Athena_Backend SHALL log the rate-limit event with the source IP, endpoint, and the number of requests that triggered the block
4. IF the security logging mechanism fails to write a log entry, THEN THE Athena_Backend SHALL continue processing the request and record the logging failure upon the next successful write
