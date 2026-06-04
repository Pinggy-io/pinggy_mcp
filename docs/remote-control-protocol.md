# Pinggy CLI - Remote Control Protocol

This protocol lets a remote dashboard (default: `dashboard.pinggy.io`) drive a running Pinggy CLI instance over a single WebSocket connection: starting/stopping/updating/listing tunnels and reading their state.

Implementation lives in `src/remote_management/`.

## 1. Transport

- **Protocol**: WebSocket (`ws`/`wss`), single long-lived connection per CLI instance.
- **URL** (`src/remote_management/remoteManagement.ts:35`): `wss://<manage-host>/backend/api/v1/remote-management/connect`
  - `<manage-host>` defaults to `dashboard.pinggy.io`; overridable with `--manage <host>`.
  - If host has no scheme, `wss://` is assumed.
- **Auth header** (`src/remote_management/remoteManagement.ts:134`): `Authorization: Bearer <token>` - token comes from `--remote-management <TOKEN>` or `RemoteManagementConfig.apiKey`.
- **Heartbeat** (`src/remote_management/remoteManagement.ts:165`): the client sends a WebSocket `ping` every 30 s and auto-`pong`s any incoming pings (`PING_INTERVAL_MS = 30000`).
- **Reconnect** (`src/remote_management/remoteManagement.ts:119`): on any disconnect that is not 401, retry every 5 s (`RECONNECT_SLEEP_MS = 5000`) until SIGINT or `closeRemoteManagement()`.
- **Encoding**: every WebSocket frame is a UTF-8 JSON object.

## 2. Connection handshake

The server speaks first; the client speaks once unprompted, then becomes a request handler.

1. Client opens WebSocket with the bearer header.
2. **Server → client (first frame)** - `ConnectionStatus` (`src/remote_management/websocket_handlers.ts:11`):
   ```json
   { "success": true, "error_code": 0, "error_msg": "" }
   ```
   If `success === false`, the client logs `error_msg` and closes.
3. **Client → server (immediately after)** - version announcement (`src/remote_management/websocket_handlers.ts:309`):
   ```json
   {
     "command": "get-version",
     "requestid": "0",
     "response": "{\"cli_version\":\"0.4.6\"}",
     "error": false
   }
   ```
   Note: this initial frame uses the **response shape**, not a request. After this, the client is a pure request handler.
4. From then on, the server sends `WebSocketRequest` frames; the client replies with `ResponseObj` frames.

A `401` on upgrade throws `RemoteManagementUnauthorizedError` ("Unauthorized. Please enter a valid token.") and bypasses reconnect - this is the only fatal error (`src/remote_management/remoteManagement.ts:189`).

## 3. Message envelopes

All requests and responses are JSON. The protocol is request/response only - there is no server‑push event channel; the server polls (`list` / `list-v2`) to learn about state changes.

### 3.1 Request (server → client)

`WebSocketRequest` (`src/remote_management/websocket_handlers.ts:17`):
```ts
{
  requestid: string,   // opaque; echoed in response
  command: string,     // case-insensitive command name
  data?: string        // JSON-encoded payload (a stringified object)
}
```
`data` is a **stringified** JSON object - it is JSON inside JSON. The handler `JSON.parse`s it into the per-command schema.

### 3.2 Response (client → server)

`ResponseObj` (`src/types.ts:130`, serialized at `src/remote_management/websocket_handlers.ts:41`):
```ts
{
  requestid: string,             // echo of request.requestid
  command:   string,             // echo of request.command
  error:     boolean,            // true => use errorresponse; false => use response
  response:  string,             // base64-encoded UTF-8 JSON of the result
  errorresponse: { code: ErrorCodeType, message: string }  // populated only when error=true
}
```
The success payload is **base64-encoded** before being placed in `response`. The `get-version` reply is the one exception - it puts a raw JSON string in `response` (no base64).

### 3.3 Errors

`ErrorCodeType` (`src/types.ts:74`, exposed via the `ErrorCode` map):

| Code (wire value) | Meaning |
|---|---|
| `INVALID_REQUEST_METHOD` | unused on this transport |
| `COULD_NOT_READ_BODY` | request body could not be read |
| `INTERNAL_SERVER_ERROR` | catch-all |
| `INVALID_DATA_FORMAT` | Zod validation of `data` failed |
| `ERROR_STARTING_TUNNEL` | tunnel start failed |
| `TUNNEL_WITH_ID_OR_CONFIG_ID_NOT_FOUND` | unknown `tunnelID` on get/stop/restart |
| `TUNNEL_WITH_ID_OR_CONFIG_ID_ALREADY_RUNNING` | duplicate start |
| `WEBSOCKET_UPGRADE_FAILED` | upgrade-time |
| `REMOTE_MANAGEMENT_ALREADY_RUNNING` / `_NOT_RUNNING` | lifecycle |
| `REMOTE_MANAGEMENT_DESERIALIZATION_FAILED` | bad envelope |

An unknown `command` returns `INTERNAL_SERVER_ERROR` with message `"Invalid command"` (`src/remote_management/websocket_handlers.ts:294`).

## 4. Commands

Routed by `WebSocketCommandHandler.handle()` (`src/remote_management/websocket_handlers.ts:244`). All command names are **lowercased** before dispatch.

| Command | `data` schema | Success payload |
|---|---|---|
| `start` | `StartSchema` | `TunnelResponse` |
| `start-v2` | `StartV2Schema` | `TunnelResponseV2` |
| `stop` | `StopSchema` | `TunnelResponse` |
| `get` | `GetSchema` (= `StopSchema`) | `TunnelResponse` |
| `restart` | `RestartSchema` (= `StopSchema`) | `TunnelResponse` |
| `updateconfig` | `UpdateConfigSchema` | `TunnelResponse` |
| `update-config-v2` | `UpdateConfigV2Schema` | `TunnelResponseV2` |
| `list` | none | `TunnelResponse[]` |
| `list-v2` | none | `TunnelResponseV2[]` |
| `get-version` | none | `{ cli_version: string }` (raw, not base64) |

`start`, `restart`, `updateconfig`, `update-config-v2` all run with `noWait=true`: they return a "starting" placeholder response immediately (`buildPendingTunnelResponse(...)`) and continue the work in the background. The server is expected to poll with `list`/`list-v2`/`get` until `remoteurls` populate and `status.state` becomes `running`.

Schemas (`src/remote_management/remote_schema.ts`):

```ts
StartSchema           = { tunnelID?: string|null, tunnelConfig: TunnelConfig }
StartV2Schema         = { tunnelID?: string|null, tunnelConfig: TunnelConfigV1 }
StopSchema            = { tunnelID: string (min 1) }
GetSchema             = StopSchema
RestartSchema         = StopSchema
UpdateConfigSchema    = { tunnelConfig: TunnelConfig }
UpdateConfigV2Schema  = { tunnelConfig: TunnelConfigV1 }
```

## 5. TunnelConfig (legacy v1) - `src/remote_management/remote_schema.ts:23`

Flat, snake-case, all-required-by-default. Used by `start`, `updateconfig`, returned by `list`/`get`/`stop`/`restart`.

Selected fields (full list in source):

- **Identity**: `configid`, `configname`
- **Server**: `serveraddress`, `serverport`, `token`, `regioncode`
- **Local target**: `forwardedhost`, `localport`, `type` (`http|tcp|udp|tls|tlstcp`)
- **Auth**: `basicauth: [{username,password}] | null`, `bearerauth: string[] | null`, `ipwhitelist: string[] | null`
- **HTTP**: `httpsOnly`, `fullRequestUrl`, `allowPreflight` *or* `allowpreflight` (legacy alias - at least one must be present; both get filled in via Zod transform), `xff` (`"1"` or `""`), `headermodification: [{key, value?: string[], type: "add"|"remove"|"update"}]`, `greetmsg?`
- **Reverse proxy / TLS**: `noReverseProxy`, `localsservertls: bool|string`, `localservertlssni: string|null`
- **Lifecycle**: `autoreconnect`, `force`, `statusCheckInterval`, `tunnelTimeout`
- **Web debugger**: `webdebuggerport`, `internalwebdebuggerport`
- **Multi-forwarding**: `additionalForwarding?: [{localDomain, localPort, remoteDomain?, remotePort?}]`
- **File serving**: `serve?`

`allowPreflight` is stripped from outgoing responses - see the workaround at `src/remote_management/websocket_handlers.ts:227`.

## 6. TunnelConfigV1 (modern) - `src/remote_management/remote_schema.ts:117`

Cleaner, camelCase, most fields optional. Used by `*-v2` commands.

```ts
{
  // meta
  version: string,           // "1.0"
  name: string,
  configId: string,

  // server
  serverAddress?: string,    // e.g. "a.pinggy.io:443"
  token?: string,
  autoReconnect?: boolean,
  reconnectInterval?: number,
  maxReconnectAttempts?: number,
  force: boolean,
  keepAliveInterval?: number,

  webDebugger: string,       // e.g. "localhost:4300"

  // forwarding: either a single URL string, or an array of entries
  forwarding: string | [
    { listenAddress?: string, address: string, type?: "http"|"tcp"|"udp"|"tls"|"tlstcp" }
  ],

  // auth & security
  ipWhitelist?: string[],
  basicAuth?:    [{ username, password }],
  bearerTokenAuth?: string[],
  headerModification?: [{ key, value?: string[], type: "add"|"remove"|"update" }],

  // http behavior
  reverseProxy?: boolean,
  xForwardedFor?: boolean,
  httpsOnly?: boolean,
  originalRequestUrl?: boolean,
  allowPreflight?: boolean,
  serve?: string,

  // free-form extension bag
  optional?: Record<string, unknown>
}
```

## 7. TunnelResponse / TunnelResponseV2 - `src/remote_management/handler.ts:17`

```ts
TunnelResponse = {
  tunnelid: string,
  remoteurls: string[],          // public URLs assigned by Pinggy server (empty until live)
  tunnelconfig: TunnelConfig,
  status: Status,
  stats: TunnelUsageType
}

TunnelResponseV2 = TunnelResponse with tunnelconfig: TunnelConfigV1, plus greetmsg?: string
```

### Status (`src/types.ts:58`)
```ts
{
  state: "idle" | "starting" | "running" | "live" | "closed" | "exited",
  errorcode: "" | "non_responsive" | "failed_to_connect"
            | "additional_forwarding_error" | "webdebugger_error",
  errormsg: string,
  createdtimestamp: ISO8601,
  starttimestamp:   ISO8601,
  endtimestamp:     ISO8601,
  warnings: [{ code: "INVALID_TUNNEL_SERVE_PATH" | "UNKNOWN_WARNING", message: string }],
  lastError?: { message: string, timestamp: string, isFatal: boolean }
}
```
Note `newStatus` (`src/types.ts:160`) normalizes `live → running`, `closed → exited` before sending out.

### Stats - `TunnelUsageType` (from `@pinggy/pinggy`)
```ts
{
  numLiveConnections, numTotalConnections,
  numTotalReqBytes, numTotalResBytes, numTotalTxBytes,
  elapsedTime
}
```

## 8. Lifecycle / entry points

In `src/remote_management/remoteManagement.ts`:

- `parseRemoteManagement(values)` - CLI bridge; reads `--remote-management` and `--manage`, builds the WS URL via `buildRemoteManagementWsUrl`, calls `initiateRemoteManagement`.
- `initiateRemoteManagement(config)` - **blocking**: connect → handle messages → reconnect on close → loop until SIGINT or `closeRemoteManagement()`.
- `startRemoteManagement(config)` - **non-blocking**: returns a promise that resolves on the *first* `open` (or rejects on auth failure); the connect/reconnect loop continues in the background.
- `closeRemoteManagement(timeoutMs = 10000)` - sets stop flag, closes the socket, waits up to `timeoutMs` for `RUNNING` state to clear.
- `getRemoteManagementState()` - returns `{ status, errorMessage }` where `status ∈ "CONNECTING" | "RUNNING" | "DISCONNECTING" | "NOT_RUNNING" | "RECONNECTING" | "ERROR"`.

A single module-level `currentWs` is tracked for cleanup; only one connection runs at a time.

## 9. UI hook - `src/remote_management/websocket_printer.ts`

`remoteManagementWebSocketPrinter` is a singleton consulted by every command handler to render CLI feedback (spinners, success/fail lines, public URLs once they appear). It:

- queues a "starting tunnel <name>" spinner on every `start`/`start-v2` (`queueStart`),
- watches `list`/`list-v2` results (`monitorList`) and finalizes pending starts when `remoteurls` arrives,
- prints stop / restart progress,
- times out pending starts after 5 minutes (`PENDING_START_TIMEOUT_MS`).

It is purely local UX - it never sends frames on the wire.

## 10. End-to-end example flow

```
client (CLI)                                server (dashboard)
   |                                              |
   |--- WS connect, Authorization: Bearer ... --->|
   |                                              |
   |<-- {"success":true}  (ConnectionStatus) -----|
   |                                              |
   |--- {"command":"get-version","requestid":"0",
   |     "response":"{\"cli_version\":\"0.4.6\"}",
   |     "error":false}                       --->|
   |                                              |
   |<-- {"requestid":"r1","command":"start",
   |     "data":"{\"tunnelConfig\":{...}}"} ------|
   |                                              |
   |--- {"requestid":"r1","command":"start",
   |     "error":false,
   |     "response":"<base64 of TunnelResponse
   |       with state=\"starting\", remoteurls=[]>",
   |     "errorresponse":{}}                  --->|
   |                                              |
   |  ... server polls ...                        |
   |<-- {"requestid":"r2","command":"list-v2"} ---|
   |--- {response: base64(TunnelResponseV2[]
   |     with remoteurls populated, state=running)}
   |                                              |
   |<--- ping ----                                |
   |---- pong --->                                |
```

---

## File map

| File | Role | Key exports |
|---|---|---|
| `src/remote_management/remoteManagement.ts` | WS lifecycle, auth, reconnect | `initiateRemoteManagement`, `startRemoteManagement`, `closeRemoteManagement`, `parseRemoteManagement`, `buildRemoteManagementWsUrl`, `getRemoteManagementState`, `RemoteManagementUnauthorizedError` |
| `src/remote_management/websocket_handlers.ts` | Envelope parsing, command dispatch, response framing | `WebSocketCommandHandler`, `WebSocketRequest`, `ConnectionStatus`, `sendVersionResponse`, `handleConnectionStatusMessage` |
| `src/remote_management/remote_schema.ts` | Zod schemas + config converters | `TunnelConfigSchema`, `TunnelConfigV1Schema`, `Start*`, `Stop*`, `UpdateConfig*` schemas, `pinggyOptionsToTunnelConfig(V1)`, `tunnelConfigToPinggyOptions` |
| `src/remote_management/handler.ts` | Tunnel CRUD bridged to `TunnelManager` | `TunnelOperations`, `TunnelResponse`, `TunnelResponseV2` |
| `src/remote_management/websocket_printer.ts` | Local CLI spinners/feedback (no wire I/O) | `remoteManagementWebSocketPrinter` |
| `src/types.ts` | Shared types | `ResponseObj`, `ErrorCode`, `Status`, `TunnelStateType`, `RemoteManagementStatus`, … |
