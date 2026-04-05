import os
from typing import Any, Dict

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from requests import HTTPError
from werkzeug.exceptions import HTTPException

from smartid_client import SmartIDClient, SmartIDConfig


load_dotenv()


def create_client() -> SmartIDClient:
    config = SmartIDConfig(
        # Demo-safe defaults help avoid invalid empty RP values in live misconfiguration cases.
        relying_party_uuid=os.getenv("SMARTID_RELYING_PARTY_UUID", "00000000-0000-4000-8000-000000000000"),
        relying_party_name=os.getenv("SMARTID_RELYING_PARTY_NAME", "DEMO"),
        host_url=os.getenv("SMARTID_HOST_URL", "https://sid.demo.sk.ee/smart-id-rp"),
        api_version=os.getenv("SMARTID_API_VERSION", "v3"),
        brokered_rp_name=os.getenv("SMARTID_BROKERED_RP_NAME", ""),
        debug=os.getenv("SMARTID_DEBUG", "false").lower() == "true",
        timeout_seconds=int(os.getenv("SMARTID_TIMEOUT_SECONDS", "30")),
    )
    return SmartIDClient(config)


app = Flask(__name__)
smartid_client = create_client()

@app.get("/")
@app.get("/smart-id")
@app.get("/smart-id/")
def index() -> Any:
    return render_template("index.html")


@app.get("/health")
@app.get("/smart-id/health")
def health() -> Any:
    return jsonify({"status": "ok"})


@app.post("/api/auth/request-payload")
@app.post("/smart-id/api/auth/request-payload")
def build_request_payload() -> Any:
    body: Dict[str, Any] = request.get_json(silent=True) or {}
    payload = smartid_client.build_authentication_request(
        initial_callback_url=body.get("initialCallbackUrl"),
        certificate_level=body.get("certificateLevel", "QUALIFIED"),
        hash_algorithm=body.get("hashAlgorithm", "SHA-512"),
        display_text_60=body.get("displayText60", "Authenticate with Smart-ID"),
        request_properties=body.get("requestProperties"),
        capabilities=body.get("capabilities"),
    )
    return jsonify(payload)


@app.post("/api/auth/device-link/anonymous")
@app.post("/smart-id/api/auth/device-link/anonymous")
def start_device_link_anonymous() -> Any:
    payload = request.get_json(force=True)
    required_fields = [
        "relyingPartyUUID",
        "relyingPartyName",
        "signatureProtocol",
        "signatureProtocolParameters",
        "interactions",
    ]
    missing = [field for field in required_fields if not payload.get(field)]
    if missing:
        return jsonify({"error": f"Invalid payload: missing required field(s): {', '.join(missing)}"}), 400

    response, session_start_ms = smartid_client.start_authenticate_anonymous_device_link(payload)
    return jsonify({"sessionStartTime": session_start_ms, "response": response})


@app.post("/api/auth/device-link/etsi/<path:id_code>")
@app.post("/smart-id/api/auth/device-link/etsi/<path:id_code>")
def start_device_link_by_etsi(id_code: str) -> Any:
    payload = request.get_json(force=True)
    response, session_start_ms = smartid_client.start_authenticate_device_link_by_etsi(id_code, payload)
    return jsonify({"sessionStartTime": session_start_ms, "response": response})


@app.post("/api/auth/device-link/document/<path:document_number>")
@app.post("/smart-id/api/auth/device-link/document/<path:document_number>")
def start_device_link_by_document(document_number: str) -> Any:
    payload = request.get_json(force=True)
    response, session_start_ms = smartid_client.start_authenticate_device_link_by_document(document_number, payload)
    return jsonify({"sessionStartTime": session_start_ms, "response": response})


@app.post("/api/auth/notification/etsi/<path:id_code>")
@app.post("/smart-id/api/auth/notification/etsi/<path:id_code>")
def start_notification_by_etsi(id_code: str) -> Any:
    payload = request.get_json(force=True)
    response = smartid_client.start_authenticate_notification_by_etsi(id_code, payload)
    return jsonify(response)


@app.post("/api/auth/notification/document/<path:document_number>")
@app.post("/smart-id/api/auth/notification/document/<path:document_number>")
def start_notification_by_document(document_number: str) -> Any:
    payload = request.get_json(force=True)
    response = smartid_client.start_authenticate_notification_by_document(document_number, payload)
    return jsonify(response)


@app.get("/api/session/<session_id>")
@app.get("/smart-id/api/session/<session_id>")
def get_session_status(session_id: str) -> Any:
    timeout_ms = request.args.get("timeoutMs", type=int)
    response = smartid_client.get_session_status(session_id, timeout_ms)
    return jsonify(response)


@app.post("/api/session/<session_id>/poll")
@app.post("/smart-id/api/session/<session_id>/poll")
def poll_session_result(session_id: str) -> Any:
    body: Dict[str, Any] = request.get_json(silent=True) or {}
    response = smartid_client.poll_for_session_result(
        session_id=session_id,
        max_wait_ms=int(body.get("maxWaitMs", 60000)),
        poll_interval_ms=int(body.get("pollIntervalMs", 2000)),
        max_attempts=body.get("maxAttempts"),
    )
    return jsonify(response)


@app.post("/api/device-link-url")
@app.post("/smart-id/api/device-link-url")
def create_device_link_url() -> Any:
    body = request.get_json(force=True)
    url = smartid_client.create_device_link_url(
        session=body["session"],
        payload=body["payload"],
        session_start_ms=int(body["sessionStartTime"]),
        device_link_type=body.get("deviceLinkType", "Web2App"),
        lang=body.get("lang", "eng"),
        elapsed_seconds=body.get("elapsedSeconds"),
    )
    return jsonify({"url": url})


@app.errorhandler(HTTPError)
def handle_http_error(err: HTTPError) -> Any:
    status = 502
    details = "Smart-ID upstream request failed"
    if err.response is not None:
        status = err.response.status_code
        details = " ".join((err.response.text or "").split())[:220]
    return jsonify({"error": details}), status


@app.errorhandler(Exception)
def handle_error(err: Exception) -> Any:
    if isinstance(err, HTTPException):
        return jsonify({"error": err.description}), err.code
    return jsonify({"error": str(err)}), 400


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=True)