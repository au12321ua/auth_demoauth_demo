from datetime import datetime, timezone

from flask import Flask, jsonify, request


app = Flask(__name__)


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "business-api"})


@app.get("/api/v1/business/profile")
def profile():
    user_id = request.headers.get("X-User-ID", "")
    role = request.headers.get("X-User-Role", "")
    token_jti = request.headers.get("X-Token-JTI", "")
    auth_type = request.headers.get("X-Auth-Type", "")
    refresh_recommended = request.headers.get("X-Refresh-Recommended", "false")

    if not user_id:
        return jsonify({"error": "missing_gateway_identity_headers"}), 401

    return jsonify(
        {
            "service": "business-api",
            "user_id": user_id,
            "role": role,
            "token_jti": token_jti,
            "auth_type": auth_type,
            "refresh_recommended": refresh_recommended,
            "received_at": datetime.now(timezone.utc).isoformat(),
        }
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=9000, debug=True)
