# Smart-ID Client (Python Flask)

A lightweight Python 3 + Flask Smart-ID client service for starting authentication sessions, checking session status, polling results, and generating signed device-link URLs.

This project is inspired by the Go implementation:
https://github.com/plir-eu/smart-id-client

It is a Python Flask version of the same core idea: provide a clean server-side integration layer for Smart-ID RP API flows.

Online demo:

https://creatorsofcode.com/smart-id/
## Features

- Authentication payload builder endpoint
- Device-link authentication start endpoints
- Notification authentication start endpoints
- Session status endpoint
- Session polling endpoint
- Device-link URL generation endpoint
- Simple browser demo page for clickable auth flow actions

## Project Structure

- app.py: Flask application and API routes
- smartid_client.py: Smart-ID API client logic
- templates/index.html: Browser demo view
- requirements.txt: Python dependencies
- .env.example: Demo environment configuration template

## Requirements

- Python 3.10+
- Smart-ID demo or production credentials

## Quick Start

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open:
- http://127.0.0.1:5000/
- http://127.0.0.1:5000/health

Online subpath support:
- If your server exposes the app under `/smart-id/`, the same UI and API calls now work under that prefix as well.
- Supported health endpoint in that mode: `/smart-id/health`.

## Environment Variables

Copy `.env.example` to `.env` and adjust values if needed.

- SMARTID_RELYING_PARTY_UUID
- SMARTID_RELYING_PARTY_NAME
- SMARTID_HOST_URL
- SMARTID_API_VERSION
- SMARTID_BROKERED_RP_NAME
- SMARTID_DEBUG
- SMARTID_TIMEOUT_SECONDS
- PORT

## Main Endpoints

- POST /api/auth/request-payload
- POST /api/auth/device-link/anonymous
- POST /api/auth/device-link/etsi/<id_code>
- POST /api/auth/device-link/document/<document_number>
- POST /api/auth/notification/etsi/<id_code>
- POST /api/auth/notification/document/<document_number>
- GET /api/session/<session_id>
- POST /api/session/<session_id>/poll
- POST /api/device-link-url

## Notes

- The included Flask server is intended for development and integration testing.
- For production, use a production-grade WSGI server and secure configuration.
