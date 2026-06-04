"""OAuth 2.0 Device Authorization Grant flow for Pinggy authentication."""

import asyncio
import base64
import os
import time
from typing import Optional

import httpx

from .config import clear_oauth_session, get_oauth_session, save_oauth_session

# Pinggy OAuth constants — CLIENT_ID and URLs are public identifiers.
# CLIENT_SECRET is not hardcoded; it is returned by the backend in the
# device_authorization response and captured per-session.
PINGGY_BACKEND_URL = os.getenv(
    "PINGGY_BACKEND_URL", "https://dashboard.pinggy.io/backend"
)
CLIENT_ID = os.getenv("PINGGY_CLIENT_ID", "mcp_client")
SCOPE = os.getenv("PINGGY_SCOPE", "profile")

# Polling constants
POLLING_INTERVAL = 3   # seconds
POLLING_TIMEOUT = 300  # seconds (default, overridden by server response)
TOKEN_REFRESH_BUFFER = 30  # seconds before expiry to trigger refresh


class OAuthManager:
    """Manages OAuth 2.0 Device Authorization Grant flow."""

    def __init__(self):
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.expires_at: Optional[int] = None  # epoch milliseconds
        self.user_email: Optional[str] = None
        self.client_secret: Optional[str] = None  # captured from device_authorization response
        self.device_code: Optional[str] = None
        self.polling_task: Optional[asyncio.Task] = None
        self.last_error: Optional[str] = None

    def _get_auth_headers(self) -> dict[str, str]:
        """
        Build Basic auth headers using CLIENT_ID and the per-session
        client_secret captured from the device_authorization response.
        """
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if self.client_secret:
            credentials = base64.b64encode(
                f"{CLIENT_ID}:{self.client_secret}".encode()
            ).decode()
            headers["Authorization"] = f"Basic {credentials}"
        return headers

    async def start_device_auth(self) -> dict:
        """
        Initiate device code flow.

        Sends only client_id (no secret) to /oauth2/device_authorization.
        The server returns a client_secret in the response, which is
        captured and stored for use in subsequent token polling and refresh.

        Returns: {verification_uri_complete, user_code, expires_in} or {error}
        """
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{PINGGY_BACKEND_URL}/oauth2/device_authorization",
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    data={
                        "client_id": CLIENT_ID,
                        "scope": SCOPE,
                    },
                    timeout=10,
                )

            if response.status_code != 200:
                error_data = response.json()
                return {"error": error_data.get("error", "Device authorization failed")}

            data = response.json()

            # Capture per-session client_secret issued by the server
            self.client_secret = data.get("client_secret")
            self.device_code = data.get("device_code")
            expires_in = data.get("expires_in", POLLING_TIMEOUT)

            # Strip /backend from URLs if present (backend returns internal paths)
            verification_uri_complete = data.get(
                "verification_uri_complete", ""
            ).replace("/backend", "")

            # Start background polling
            self.polling_task = asyncio.create_task(
                self._poll_for_tokens(expires_in)
            )

            return {
                "verification_uri_complete": verification_uri_complete,
                "user_code": data.get("user_code"),
                "expires_in": expires_in,
            }

        except httpx.TimeoutException:
            return {"error": "Device authorization request timed out"}
        except httpx.RequestError as e:
            return {"error": f"Device authorization request failed: {e}"}
        except Exception as e:
            return {"error": f"Unexpected error: {e}"}

    async def _poll_for_tokens(self, timeout_seconds: int) -> None:
        """
        Poll token endpoint every 3 seconds until tokens received or timeout.
        Uses the client_secret captured from device_authorization.
        Stores tokens to disk on success.
        """
        max_time = time.time() + timeout_seconds
        self.last_error = None

        while time.time() < max_time:
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        f"{PINGGY_BACKEND_URL}/oauth2/token",
                        headers=self._get_auth_headers(),
                        data={
                            "client_id": CLIENT_ID,
                            "scope": SCOPE,
                            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                            "device_code": self.device_code,
                        },
                        timeout=10,
                    )

                data = response.json()

                # Still waiting for user authorization
                if data.get("error") == "authorization_pending":
                    await asyncio.sleep(POLLING_INTERVAL)
                    continue

                # Terminal error (access_denied, expired_token, invalid_grant, etc.)
                if data.get("error"):
                    self.last_error = data.get("error")
                    self.polling_task = None
                    return

                # Success
                if response.status_code == 200 and data.get("access_token"):
                    self.access_token = data.get("access_token")
                    self.refresh_token = data.get("refresh_token")
                    expires_in = data.get("expires_in", 3600)
                    self.expires_at = int((time.time() + expires_in) * 1000)
                    self.last_error = None

                    await self._fetch_and_save_profile()
                    self.polling_task = None
                    return

                # Unexpected response
                self.last_error = f"Unexpected response: {data}"
                self.polling_task = None
                return

            except httpx.TimeoutException:
                await asyncio.sleep(POLLING_INTERVAL)
                continue
            except httpx.RequestError:
                await asyncio.sleep(POLLING_INTERVAL)
                continue
            except Exception as e:
                self.last_error = f"Polling error: {e}"
                self.polling_task = None
                return

        # Timeout reached
        self.last_error = "Authentication timed out"
        self.polling_task = None

    async def _fetch_and_save_profile(self) -> None:
        """Fetch user profile and save OAuth session to disk."""
        try:
            profile = await self.get_profile()
            user_email = profile.get("email", "")
        except Exception:
            user_email = ""

        self.user_email = user_email
        save_oauth_session(
            access_token=self.access_token,
            refresh_token=self.refresh_token,
            expires_at=self.expires_at,
            user_email=user_email,
            client_secret=self.client_secret,
        )

    async def get_profile(self) -> dict:
        """
        Fetch authenticated user profile.
        Requires valid access token.
        """
        if not self.access_token:
            raise RuntimeError("Not authenticated")

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{PINGGY_BACKEND_URL}/api/v1/profile/",
                    headers={
                        "Authorization": f"Bearer {self.access_token}",
                        "Content-Type": "application/json",
                    },
                    timeout=10,
                )

            if response.status_code == 401:
                self.logout()
                raise RuntimeError("Access token invalid")

            if response.status_code != 200:
                raise RuntimeError(f"Profile fetch failed: {response.status_code}")

            return response.json()

        except httpx.TimeoutException:
            raise RuntimeError("Profile fetch timed out")
        except httpx.RequestError as e:
            raise RuntimeError(f"Profile fetch failed: {e}")

    async def refresh_if_needed(self) -> bool:
        """
        Refresh access token if it expires in < TOKEN_REFRESH_BUFFER seconds.
        Returns True if token was refreshed, False if still valid.
        """
        if not self.refresh_token or not self.expires_at:
            return False

        time_until_expiry = (self.expires_at - int(time.time() * 1000)) / 1000
        if time_until_expiry > TOKEN_REFRESH_BUFFER:
            return False

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{PINGGY_BACKEND_URL}/oauth2/token",
                    headers=self._get_auth_headers(),
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": self.refresh_token,
                    },
                    timeout=10,
                )

            data = response.json()

            if response.status_code != 200 and "invalid_grant" in str(
                data.get("error", "")
            ):
                self.logout()
                raise RuntimeError("Refresh token invalid. Please re-authenticate.")

            if response.status_code != 200:
                raise RuntimeError(f"Token refresh failed: {data.get('error')}")

            self.access_token = data.get("access_token")
            self.refresh_token = data.get("refresh_token")
            expires_in = data.get("expires_in", 3600)
            self.expires_at = int((time.time() + expires_in) * 1000)

            save_oauth_session(
                access_token=self.access_token,
                refresh_token=self.refresh_token,
                expires_at=self.expires_at,
                user_email=self.user_email or "",
                client_secret=self.client_secret,
            )

            return True

        except httpx.TimeoutException:
            raise RuntimeError("Token refresh timed out")
        except httpx.RequestError as e:
            raise RuntimeError(f"Token refresh failed: {e}")

    def get_current_token(self) -> Optional[str]:
        """
        Return access token if valid (not expired).
        Does NOT trigger refresh — call refresh_if_needed() first.
        """
        if not self.access_token or not self.expires_at:
            return None
        if int(time.time() * 1000) > self.expires_at:
            return None
        return self.access_token

    def is_authenticated(self) -> bool:
        """Check if currently authenticated with a valid (non-expired) token."""
        return self.get_current_token() is not None

    def is_polling(self) -> bool:
        """Check if device code polling is in progress."""
        return self.polling_task is not None and not self.polling_task.done()

    def logout(self) -> None:
        """Clear OAuth session from memory and disk."""
        if self.polling_task and not self.polling_task.done():
            self.polling_task.cancel()

        self.access_token = None
        self.refresh_token = None
        self.expires_at = None
        self.user_email = None
        self.client_secret = None
        self.device_code = None
        self.polling_task = None
        self.last_error = None

        clear_oauth_session()

    def load_from_disk(self) -> None:
        """Load OAuth session (including captured client_secret) from config file."""
        session = get_oauth_session()
        if session:
            self.access_token = session.get("access_token")
            self.refresh_token = session.get("refresh_token")
            self.expires_at = session.get("expires_at")
            self.user_email = session.get("user_email")
            self.client_secret = session.get("client_secret")
