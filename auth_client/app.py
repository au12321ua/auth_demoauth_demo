import json
import os
import time
import uuid
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from flask import Flask, jsonify, make_response, request


ACCESS_TTL_SECONDS = 15 * 60
REFRESH_TTL_SECONDS = 7 * 24 * 60 * 60
REFRESH_REMIND_THRESHOLD_SECONDS = 5 * 60
KEY_DIR = Path(__file__).parent / "keys"
PRIVATE_KEY_PATH = KEY_DIR / "private.pem"
PUBLIC_KEY_PATH = KEY_DIR / "public.pem"

DEMO_USERS = {
    "admin": {
        "password": "admin123",
        "user_id": "user_123",
        "role": "role_admin",
    },
    "operator": {
        "password": "operator123",
        "user_id": "user_456",
        "role": "role_operator",
    },
}

app = Flask(__name__)


def ensure_rsa_keypair() -> None:
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    if PRIVATE_KEY_PATH.exists() and PUBLIC_KEY_PATH.exists():
        return

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    PRIVATE_KEY_PATH.write_bytes(private_pem)
    PUBLIC_KEY_PATH.write_bytes(public_pem)


def load_private_key() -> str:
    ensure_rsa_keypair()
    return PRIVATE_KEY_PATH.read_text(encoding="utf-8")


def load_public_key() -> str:
    ensure_rsa_keypair()
    return PUBLIC_KEY_PATH.read_text(encoding="utf-8")


def issue_access_token(user_id: str, role: str) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,
        "role": role,
        "jti": f"acc_{uuid.uuid4().hex}",
        "type": "access",
        "aud": "api-gateway",
        "iat": now,
        "exp": now + ACCESS_TTL_SECONDS,
    }
    return jwt.encode(payload, load_private_key(), algorithm="RS256")


def issue_refresh_token(user_id: str, role: str) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,
        "role": role,
        "jti": f"ref_{uuid.uuid4().hex}",
        "type": "refresh",
        "aud": "auth-server",
        "iat": now,
        "exp": now + REFRESH_TTL_SECONDS,
    }
    return jwt.encode(payload, load_private_key(), algorithm="RS256")


def decode_token(token: str, expected_aud: str) -> dict:
    return jwt.decode(
        token,
        load_public_key(),
        algorithms=["RS256"],
        audience=expected_aud,
    )


def read_bearer_token() -> str:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return ""
    return auth_header[len("Bearer ") :].strip()


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "auth-client"})


@app.post("/api/v1/auth/login")
def login():
    body = request.get_json(silent=True) or {}
    username = body.get("username", "")
    password = body.get("password", "")

    user = DEMO_USERS.get(username)
    if not user or user["password"] != password:
        return jsonify({"error": "invalid_credentials"}), 401

    access_token = issue_access_token(user["user_id"], user["role"])
    refresh_token = issue_refresh_token(user["user_id"], user["role"])
    return jsonify(
        {
            "token_type": "Bearer",
            "access_token": access_token,
            "access_expires_in": ACCESS_TTL_SECONDS,
            "refresh_token": refresh_token,
            "refresh_expires_in": REFRESH_TTL_SECONDS,
        }
    )


@app.post("/api/v1/auth/refresh")
def refresh():
    body = request.get_json(silent=True) or {}
    refresh_token = body.get("refresh_token", "")
    if not refresh_token:
        return jsonify({"error": "missing_refresh_token"}), 400

    try:
        claims = decode_token(refresh_token, expected_aud="auth-server")
    except jwt.ExpiredSignatureError:
        return jsonify({"error": "refresh_token_expired"}), 401
    except jwt.InvalidTokenError:
        return jsonify({"error": "invalid_refresh_token"}), 401

    if claims.get("type") != "refresh":
        return jsonify({"error": "invalid_token_type"}), 401

    access_token = issue_access_token(claims["sub"], claims.get("role", "role_guest"))
    return jsonify(
        {
            "token_type": "Bearer",
            "access_token": access_token,
            "access_expires_in": ACCESS_TTL_SECONDS,
        }
    )


@app.get("/api/v1/auth/public-key")
def public_key():
    return jsonify({"algorithm": "RS256", "public_key": load_public_key()})


@app.get("/api/v1/auth/verify-access")
def verify_access():
    token = read_bearer_token()
    if not token:
        return jsonify({"error": "missing_bearer_token"}), 401

    try:
        claims = decode_token(token, expected_aud="api-gateway")
    except jwt.ExpiredSignatureError:
        return jsonify({"error": "access_token_expired"}), 401
    except jwt.InvalidTokenError:
        return jsonify({"error": "invalid_access_token"}), 401

    if claims.get("type") != "access":
        return jsonify({"error": "invalid_token_type"}), 401

    exp = int(claims["exp"])
    now = int(time.time())
    refresh_recommended = "true" if exp - now <= REFRESH_REMIND_THRESHOLD_SECONDS else "false"

    response = make_response("", 200)
    response.headers["X-Auth-User-Id"] = str(claims.get("sub", ""))
    response.headers["X-Auth-User-Role"] = str(claims.get("role", ""))
    response.headers["X-Auth-Token-Jti"] = str(claims.get("jti", ""))
    response.headers["X-Auth-Type"] = "access"
    response.headers["X-Refresh-Recommended"] = refresh_recommended
    return response


@app.get("/api/v1/auth/me")
def me():
    token = read_bearer_token()
    if not token:
        return jsonify({"error": "missing_bearer_token"}), 401

    try:
        claims = decode_token(token, expected_aud="api-gateway")
    except jwt.ExpiredSignatureError:
        return jsonify({"error": "access_token_expired"}), 401
    except jwt.InvalidTokenError:
        return jsonify({"error": "invalid_access_token"}), 401

    return jsonify(
        {
            "sub": claims.get("sub"),
            "role": claims.get("role"),
            "jti": claims.get("jti"),
            "type": claims.get("type"),
            "aud": claims.get("aud"),
            "iat": claims.get("iat"),
            "exp": claims.get("exp"),
        }
    )


if __name__ == "__main__":
    ensure_rsa_keypair()
    app.run(host="127.0.0.1", port=8000, debug=True)
