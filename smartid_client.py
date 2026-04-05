import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote, urlencode

import requests


USER_REFUSED_RESULTS = {
    "USER_REFUSED_INTERACTION",
    "USER_REFUSED_DISPLAYTEXTANDPIN",
    "USER_REFUSED_CONFIRMATIONMESSAGE",
    "USER_REFUSED_CONFIRMATIONMESSAGE_WITH_VC_CHOICE",
    "USER_REFUSED_CERT_CHOICE",
}


@dataclass
class SmartIDConfig:
    relying_party_uuid: str
    relying_party_name: str
    host_url: str = "https://rp-api.smart-id.com"
    api_version: str = "v3"
    brokered_rp_name: str = ""
    debug: bool = False
    timeout_seconds: int = 30


class SmartIDClient:
    def __init__(self, config: SmartIDConfig) -> None:
        self.config = config
        self.base_url = f"{config.host_url.rstrip('/')}/{config.api_version}"
        self.scheme_name = "smart-id"
        self.session = requests.Session()

    def set_scheme_name(self, name: str) -> None:
        self.scheme_name = name

    def build_authentication_request(
        self,
        initial_callback_url: Optional[str] = None,
        certificate_level: str = "QUALIFIED",
        hash_algorithm: str = "SHA-512",
        display_text_60: str = "Authenticate with Smart-ID",
        request_properties: Optional[Dict[str, Any]] = None,
        capabilities: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        interactions = [
            {
                "type": "displayTextAndPIN",
                "displayText60": display_text_60,
            }
        ]

        interactions_encoded = base64.b64encode(
            json.dumps(interactions, separators=(",", ":")).encode("utf-8")
        ).decode("ascii")

        payload: Dict[str, Any] = {
            "relyingPartyUUID": self.config.relying_party_uuid,
            "relyingPartyName": self.config.relying_party_name,
            "certificateLevel": certificate_level,
            "signatureProtocol": "ACSP_V2",
            "signatureProtocolParameters": {
                "rpChallenge": self.generate_rp_challenge(),
                "signatureAlgorithm": "rsassa-pss",
                "signatureAlgorithmParameters": {
                    "hashAlgorithm": hash_algorithm,
                },
            },
            "interactions": interactions_encoded,
        }

        if initial_callback_url:
            payload["initialCallbackUrl"] = initial_callback_url
        if request_properties:
            payload["requestProperties"] = request_properties
        if capabilities:
            payload["capabilities"] = capabilities

        return payload

    def start_authenticate_anonymous_device_link(
        self, payload: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], int]:
        session_start_ms = int(time.time() * 1000)
        response = self._post_json("/authentication/device-link/anonymous", payload)
        return response, session_start_ms

    def start_authenticate_device_link_by_etsi(
        self, id_code: str, payload: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], int]:
        session_start_ms = int(time.time() * 1000)
        path = f"/authentication/device-link/etsi/{quote(id_code, safe='')}"
        response = self._post_json(path, payload)
        return response, session_start_ms

    def start_authenticate_device_link_by_document(
        self, document_number: str, payload: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], int]:
        session_start_ms = int(time.time() * 1000)
        path = f"/authentication/device-link/document/{quote(document_number, safe='')}"
        response = self._post_json(path, payload)
        return response, session_start_ms

    def start_authenticate_notification_by_etsi(
        self, id_code: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        path = f"/authentication/notification/etsi/{quote(id_code, safe='')}"
        response = self._post_json(path, payload)
        response["verificationCode"] = self.compute_verification_code(
            payload["signatureProtocolParameters"]["rpChallenge"]
        )
        return response

    def start_authenticate_notification_by_document(
        self, document_number: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        path = f"/authentication/notification/document/{quote(document_number, safe='')}"
        response = self._post_json(path, payload)
        response["verificationCode"] = self.compute_verification_code(
            payload["signatureProtocolParameters"]["rpChallenge"]
        )
        return response

    def get_session_status(
        self, session_id: str, timeout_ms: Optional[int] = None
    ) -> Dict[str, Any]:
        params = {}
        if timeout_ms and timeout_ms > 0:
            params["timeoutMs"] = timeout_ms

        url = f"{self.base_url}/session/{quote(session_id, safe='')}"
        response = self.session.get(
            url,
            params=params,
            timeout=self.config.timeout_seconds,
        )
        if not response.ok:
            self._raise_upstream_error(response, url)

        data = self._decode_json_response(response, url)

        if not data.get("state"):
            raise ValueError("Invalid response from Smart-ID session API")

        return data

    def poll_for_session_result(
        self,
        session_id: str,
        max_wait_ms: int = 60000,
        poll_interval_ms: int = 2000,
        max_attempts: Optional[int] = None,
    ) -> Dict[str, Any]:
        if max_attempts is None:
            max_attempts = max(1, max_wait_ms // max(poll_interval_ms, 1))

        started = int(time.time() * 1000)
        attempts = 0

        while attempts < max_attempts:
            elapsed = int(time.time() * 1000) - started
            if elapsed >= max_wait_ms:
                raise TimeoutError("Polling exceeded max wait time")

            status = self.get_session_status(session_id, timeout_ms=poll_interval_ms)

            if status.get("state") == "COMPLETE":
                result = status.get("result") or {}
                end_result = result.get("endResult", "")

                if end_result == "OK":
                    return status
                if end_result in USER_REFUSED_RESULTS:
                    raise PermissionError("User refused interaction in Smart-ID app")

                raise RuntimeError(f"Smart-ID session failed: {end_result or 'UNKNOWN'}")

            attempts += 1
            time.sleep(poll_interval_ms / 1000)

        raise TimeoutError("Smart-ID session did not complete within polling limits")

    def create_device_link_url(
        self,
        session: Dict[str, Any],
        payload: Dict[str, Any],
        session_start_ms: int,
        device_link_type: str = "Web2App",
        lang: str = "eng",
        elapsed_seconds: Optional[int] = None,
    ) -> str:
        query = {
            "deviceLinkType": device_link_type,
            "sessionToken": session["sessionToken"],
            "sessionType": "auth",
            "version": "1.0",
            "lang": lang,
        }

        if device_link_type == "QR":
            if elapsed_seconds is None:
                elapsed_seconds = max(0, int((int(time.time() * 1000) - session_start_ms) / 1000))
            query["elapsedSeconds"] = elapsed_seconds

        unprotected_link = f"{session['deviceLinkBase']}?{urlencode(query)}"

        rp_challenge = payload["signatureProtocolParameters"]["rpChallenge"]
        rp_name_b64 = base64.b64encode(payload["relyingPartyName"].encode("utf-8")).decode("ascii")
        brokered_rp_name_b64 = base64.b64encode(
            self.config.brokered_rp_name.encode("utf-8")
        ).decode("ascii")

        actual_initial_callback_url = ""
        if device_link_type != "QR":
            actual_initial_callback_url = payload.get("initialCallbackUrl", "")

        auth_code_payload = "|".join(
            [
                self.scheme_name,
                payload["signatureProtocol"],
                rp_challenge,
                rp_name_b64,
                brokered_rp_name_b64,
                payload["interactions"],
                actual_initial_callback_url,
                unprotected_link,
            ]
        )

        try:
            session_secret = base64.b64decode(session["sessionSecret"])
            digest = hmac.new(
                session_secret,
                auth_code_payload.encode("utf-8"),
                hashlib.sha256,
            ).digest()
            auth_code = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
            return f"{unprotected_link}&authCode={auth_code}"
        except Exception:
            return unprotected_link

    @staticmethod
    def generate_rp_challenge() -> str:
        return base64.b64encode(secrets.token_bytes(64)).decode("ascii")

    @staticmethod
    def compute_verification_code(base64_challenge: str) -> str:
        try:
            challenge = base64.b64decode(base64_challenge)
        except Exception:
            return "0000"

        hashed = hashlib.sha256(challenge).digest()
        code = ((hashed[30] << 8) + hashed[31]) % 10000
        return f"{code:04d}"

    def _post_json(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        response = self.session.post(
            url,
            json=payload,
            timeout=self.config.timeout_seconds,
        )
        if not response.ok:
            self._raise_upstream_error(response, url)

        return self._decode_json_response(response, url)

    def _decode_json_response(self, response: requests.Response, url: str) -> Dict[str, Any]:
        content_type = response.headers.get("Content-Type", "")
        if "application/json" not in content_type.lower():
            body_snippet = " ".join((response.text or "").split())[:220]
            raise RuntimeError(
                "Expected JSON from Smart-ID API, "
                f"got '{content_type or 'unknown'}' from {url} (status {response.status_code}). "
                f"Body: {body_snippet}"
            )

        try:
            return response.json()
        except ValueError as exc:
            body_snippet = " ".join((response.text or "").split())[:220]
            raise RuntimeError(
                f"Failed to parse Smart-ID API JSON response from {url}. Body: {body_snippet}"
            ) from exc

    def _raise_upstream_error(self, response: requests.Response, url: str) -> None:
        detail = ""
        try:
            payload = response.json()
            detail = payload.get("detail") or payload.get("message") or str(payload)
        except ValueError:
            detail = response.text or ""

        detail = " ".join(detail.split())[:220]
        host_hint = ""
        if response.status_code == 404:
            host_hint = (
                " Check SMARTID_HOST_URL and path. Example demo host: "
                "https://sid.demo.sk.ee/smart-id-rp"
            )

        raise RuntimeError(
            f"Smart-ID API request failed ({response.status_code}) at {url}.{host_hint} "
            f"Response: {detail}"
        )