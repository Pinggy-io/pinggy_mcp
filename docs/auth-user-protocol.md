# Pinggy Dashboard — Authentication & User-Details Protocol

This document specifies the wire protocol between the Pinggy desktop app and the Pinggy backend / dashboard. It covers only the **HTTP exchange**: how the app authenticates a user via the dashboard, how it keeps that session alive, and how it fetches the authenticated user's profile.

It does **not** describe internal app architecture, IPC, UI, or tunnel/session APIs.

---

## 1. Overview

| Aspect | Value |
| --- | --- |
| Auth standard | OAuth 2.0 **Device Authorization Grant** (RFC 8628) |
| Backend base URL | `process.env.PINGGY_BACKEND_URL` (referred to below as `{BASE}`) |
| Client identification | `CLIENT_ID` + `CLIENT_SECRET` sent as HTTP **Basic** auth |
| Scope | `process.env.SCOPE` |
| Token format | OAuth 2.0 bearer access token + refresh token |
| User profile endpoint | `GET {BASE}/api/v1/profile/` |
| Logout | Local credential discard (no server-side logout endpoint is called) |

The flow is the standard RFC 8628 device flow: the app obtains a `device_code` and a `verification_uri_complete`, opens the user's default browser to that URL on the Pinggy dashboard, and polls the token endpoint until the user completes authentication in the browser.

`CLIENT_ID`, `CLIENT_SECRET`, `SCOPE`, and `PINGGY_BACKEND_URL` are injected from the environment at build/run time (`src/backend/constants.js:87-91`).

---

## 2. Common request headers

For all OAuth endpoints (`/oauth2/*`):

```
Content-Type: application/x-www-form-urlencoded
Authorization: Basic base64(CLIENT_ID + ":" + CLIENT_SECRET)
```

`src/backend/constants.js:95-99`

```js
const base64Credentials = Buffer.from(`${CLIENT_ID}:${CLIENT_SECRET}`).toString("base64");
const AUTH_API_HEADERS = {
  "Content-Type": "application/x-www-form-urlencoded",
  "Authorization": `Basic ${base64Credentials}`,
};
```

For all authenticated API endpoints (`/api/v1/*`):

```
Content-Type: application/json
Authorization: Bearer <access_token>
```

`src/backend/api/apiService.js:64-68`

---

## 3. Authentication: Device Authorization Grant

### 3.1 Sequence

```
Desktop app                       Pinggy backend / dashboard
     │                                       │
     │  ① POST /oauth2/device_authorization  │
     ├──────────────────────────────────────►│
     │                                       │
     │  ◄── { device_code,                   │
     │       verification_uri,               │
     │       verification_uri_complete,      │
     │       expires_in }                    │
     │                                       │
     │  ② User opens verification_uri_complete in their default browser
     │     and completes sign-in on the Pinggy dashboard
     │                                       │
     │  ③ POST /oauth2/token   (every 3 s)   │
     ├──────────────────────────────────────►│
     │  ◄── { error: "authorization_pending" }   ── repeat
     │                                       │
     │  ◄── { access_token, refresh_token, expires_in, … }   ── done
     │                                       │
     │  ④ GET /api/v1/profile/               │
     │     Authorization: Bearer <token>     │
     ├──────────────────────────────────────►│
     │  ◄── { user object }                  │
```

### 3.2 Step ① — Request a device code

**Request**

```
POST {BASE}/oauth2/device_authorization
Content-Type: application/x-www-form-urlencoded
Authorization: Basic base64(CLIENT_ID:CLIENT_SECRET)

client_id=<CLIENT_ID>&scope=<SCOPE>
```

`src/backend/authManager/authServices.js:25-35`

```js
fetch(`${PINGGY_BACKEND_URL}/oauth2/device_authorization`, {
  method: "POST",
  headers: AUTH_API_HEADERS,
  body: new URLSearchParams({ client_id: CLIENT_ID, scope: SCOPE }),
});
```

**Response (200 OK)**

```json
{
  "device_code": "…",
  "verification_uri":          "https://pinggy.io/.../device",
  "verification_uri_complete": "https://pinggy.io/.../device?user_code=ABCD-1234",
  "expires_in": 300
}
```

**Client-side normalisation** — the app strips a leading `/backend` segment from both verification URLs before using them, to surface the public dashboard URL rather than the internal API path:

`authServices.js:42-43`

```js
data.verification_uri          = data.verification_uri.replace("/backend", "");
data.verification_uri_complete = data.verification_uri_complete.replace("/backend", "");
```

The user is then directed to `verification_uri_complete` in their default browser. The `user_code` is also encoded as a query parameter on that URL so the dashboard can pre-fill it.

**Error responses** are returned as JSON with an `error` field; the client throws using `errorData.error` as the message (`authServices.js:36-39`).

### 3.3 Step ③ — Poll the token endpoint

While the user is authenticating in the browser, the app polls the token endpoint:

**Request**

```
POST {BASE}/oauth2/token
Content-Type: application/x-www-form-urlencoded
Authorization: Basic base64(CLIENT_ID:CLIENT_SECRET)

client_id=<CLIENT_ID>
&scope=<SCOPE>
&grant_type=urn:ietf:params:oauth:grant-type:device_code
&device_code=<device_code>
```

`src/backend/authManager/authServices.js:72-85`

**Polling cadence**

| Property | Value | Source |
| --- | --- | --- |
| Interval | **3 seconds** | `POOLING_INTERVAL` in `constants.js:92` |
| Total timeout | `expires_in` from step ① (typically 300 s) | `authServices.js:62` |

The poll loop runs `while (Date.now() < maxTime)` where `maxTime = now + expires_in*1000`. Each iteration uses an `AbortController` so the app can cancel a poll cleanly if the user dismisses the sign-in flow.

**Response — pending**

```json
{ "error": "authorization_pending" }
```

The client sleeps for `POOLING_INTERVAL` seconds and retries (`authServices.js:92-95`).

**Response — success (200 OK)**

```json
{
  "access_token":  "…",
  "refresh_token": "…",
  "expires_in":    3600,
  "token_type":    "Bearer"
}
```

The client treats the response as success when both `response.ok` is true **and** `data.access_token` is present (`authServices.js:88`). The bearer token is then used for all subsequent authenticated calls.

**Response — terminal error**

Any other `error` value (e.g. `access_denied`, `expired_token`, `invalid_grant`) terminates the poll loop with an error state (`authServices.js:96-97`). The standard RFC 8628 `slow_down` error is **not** specially handled — it would currently surface as a terminal error, so the backend should not return it.

If the loop reaches `maxTime` without a result, the client reports `"Authentication timed out"` (`authServices.js:110-112`).

### 3.4 Token shape stored locally

`src/backend/authManager/authManager.js:85-93`

```js
this.authData = {
  accessToken:  tokenData.access_token,
  refreshToken: tokenData.refresh_token,
  expiresAt:    Date.now() + (tokenData.expires_in * 1000),
};
```

`expires_in` (seconds, server-issued) is converted into an absolute epoch-millisecond `expiresAt`. The triple is then encrypted at rest via Electron `safeStorage` and written to disk with file permissions `0o600` (`src/backend/authManager/authStorage.js:10-19`).

---

## 4. Token refresh

The app refreshes pre-emptively when the access token has fewer than 30 s of life remaining (`authManager.js:65`).

**Request**

```
POST {BASE}/oauth2/token
Content-Type: application/x-www-form-urlencoded
Authorization: Basic base64(CLIENT_ID:CLIENT_SECRET)

grant_type=refresh_token&refresh_token=<refresh_token>
```

`src/backend/api/refreshToken.js:5-14`

```js
fetch(`${PINGGY_BACKEND_URL}/oauth2/token`, {
  method: "POST",
  headers: AUTH_API_HEADERS,
  body: new URLSearchParams({
    grant_type:    "refresh_token",
    refresh_token: refreshToken,
  }),
});
```

**Response (200 OK)** — same shape as the device-code success response:

```json
{ "access_token": "…", "refresh_token": "…", "expires_in": 3600, "token_type": "Bearer" }
```

If the server rotates the refresh token, the new value overwrites the old (`setTokens` is called with the full payload).

**Failure handling**

| Server response | Client behaviour |
| --- | --- |
| Non-2xx, error message contains `invalid_grant` | Refresh token is unrecoverable → drop credentials and force re-login |
| Other non-2xx | Retry up to **3 times** with delays of 1 s, 2 s, 3 s (linear backoff) |
| All retries exhausted | Drop the in-flight `Authorization` header for the next request; the resulting 401 will trigger logout |

`src/backend/authManager/authManager.js:34-56`

Concurrent callers waiting on a refresh share a single in-flight promise (`refreshingTokenPromise`, `authManager.js:68-72`), so multiple authenticated requests fired during the expiry window result in **one** refresh round-trip.

---

## 5. User details — `/api/v1/profile/`

This is the only endpoint covered here that returns user-identity data.

**When called**

* Once after a successful device-code authentication.
* Once at app startup if a previously stored, non-expired token is found.

It is not refetched by any background poll — the profile object captured at login is reused for the lifetime of the session.

**Request**

```
GET {BASE}/api/v1/profile/
Content-Type: application/json
Authorization: Bearer <access_token>
```

`src/backend/api/apiService.js:144-146`

```js
profile = {
  getUserProfile: async () => {
    return this.makeRequest("/api/v1/profile/");
  }
};
```

**Response (200 OK)**

A JSON object representing the authenticated user. The app stores the entire object verbatim; the only field consumed in the UI is `email`.

**Response error handling** — see §6.

---

## 6. Authenticated request handling (applies to `/api/v1/profile/` and any other bearer-protected endpoint)

`src/backend/api/apiService.js:29-140`

| Concern | Behaviour |
| --- | --- |
| Bearer header | Injected automatically; expiring tokens are refreshed first (see §4) |
| Default timeout | 10 s, abortable via `AbortController` (`apiService.js:51-52`) |
| 401 Unauthorized | Local credentials are discarded immediately; client throws `HttpError` with status 401 (`apiService.js:94-98`) |
| Other non-2xx | Throws `HttpError(message, status, body)`; message prefers `body.errors[].join(", ")`, then `body.error`, then `statusText` (`apiService.js:101-127`) |
| Network failure | Surfaced as an `OfflineError` (`apiService.js:83-86`) |
| Timeout | Surfaced as a `TimeoutError` (`apiService.js:79-82`) |
| Non-JSON 2xx body | Treated as a protocol violation; throws `"Unexpected response format."` (`apiService.js:130-138`) |

Note: a single 401 from any authenticated call clears stored credentials, ending the session.

---

## 7. Logout

The desktop client treats logout as a **local-only** operation: it discards `access_token`, `refresh_token`, and the encrypted on-disk copy. It does **not** call any backend endpoint to revoke or invalidate the tokens.

`src/backend/authManager/authManager.js:95-109`

The refresh and access tokens therefore remain valid on the server until they expire naturally (or until the server revokes them via some out-of-band mechanism). Any client requirement for server-side revocation would need a new endpoint added to the backend.

---

## 8. Endpoint summary

| # | Method | Path | Auth header | Body | Purpose |
| --- | --- | --- | --- | --- | --- |
| 1 | POST | `/oauth2/device_authorization` | Basic (client) | `client_id`, `scope` | Begin device-code flow; obtain `device_code` + `verification_uri_complete` |
| 2 | POST | `/oauth2/token` | Basic (client) | `client_id`, `scope`, `grant_type=urn:ietf:params:oauth:grant-type:device_code`, `device_code` | Poll for the user's completed authorization; returns tokens |
| 3 | POST | `/oauth2/token` | Basic (client) | `grant_type=refresh_token`, `refresh_token` | Refresh access token |
| 4 | GET | `/api/v1/profile/` | Bearer (user) | — | Fetch the authenticated user's profile |

`{BASE}` = `process.env.PINGGY_BACKEND_URL`.

---

## 9. File index (relevant to this protocol only)

| Concern | Path |
| --- | --- |
| Backend URL, client credentials, OAuth headers | `src/backend/constants.js` |
| Device-code request, token polling, cancellation | `src/backend/authManager/authServices.js` |
| Token state, expiry tracking, refresh orchestration | `src/backend/authManager/authManager.js` |
| Refresh-token HTTP call | `src/backend/api/refreshToken.js` |
| Authenticated HTTP client (bearer injection, error mapping) | `src/backend/api/apiService.js` |
| Encrypted on-disk token storage | `src/backend/authManager/authStorage.js` |
