import hashlib
import hmac
import json
import os
import time
from urllib.parse import parse_qsl

import requests
from flask import Flask, abort, jsonify, request
from flask_cors import CORS

BOT_TOKEN = os.environ["BOT_TOKEN"]
SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_KEY"]

app = Flask(__name__)
CORS(app, origins=["https://sakti252004.github.io"])


def db(method, table, params=None, body=None, prefer="return=representation"):
    response = requests.request(
        method,
        f"{SUPABASE_URL}/rest/v1/{table}",
        params=params,
        json=body,
        headers={
            "apikey": SUPABASE_KEY,
            "Authorization": f"Bearer {SUPABASE_KEY}",
            "Prefer": prefer,
        },
        timeout=20,
    )
    response.raise_for_status()
    return response.json() if response.content else []


def telegram_user():
    """Check that the request really came from Telegram, then save the user."""
    data = dict(parse_qsl(request.headers.get("X-Init-Data", "")))
    received = data.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), received.encode()):
        abort(401)
    if time.time() - int(data.get("auth_date", 0)) > 86400:
        abort(401)
    user = json.loads(data["user"])
    db("POST", "users", params={"on_conflict": "id"},
       body={"id": user["id"], "name": user.get("first_name", "")},
       prefer="resolution=merge-duplicates")
    return user


@app.get("/")
def health():
    return jsonify(status="QuizNova backend is running")


@app.get("/me")
def me():
    user = telegram_user()
    return jsonify(db("GET", "users", params={"id": f"eq.{user['id']}"})[0])


@app.get("/quizzes")
def list_quizzes():
    user = telegram_user()
    return jsonify(db("GET", "quizzes",
                      params={"owner_id": f"eq.{user['id']}", "order": "id.desc"}))


@app.post("/quizzes")
def create_quiz():
    user = telegram_user()
    data = request.get_json(silent=True) or {}
    title, questions = data.get("title"), data.get("questions")
    if not title or not isinstance(questions, list) or not questions:
        abort(400)
    rows = db("POST", "quizzes", body={
        "owner_id": user["id"], "title": title, "questions": questions})
    return jsonify(rows[0]), 201


@app.delete("/quizzes/<int:quiz_id>")
def delete_quiz(quiz_id):
    user = telegram_user()
    owned = db("GET", "quizzes",
               params={"id": f"eq.{quiz_id}", "owner_id": f"eq.{user['id']}"})
    if not owned:
        abort(404)
    db("DELETE", "scores", params={"quiz_id": f"eq.{quiz_id}"})
    db("DELETE", "quizzes", params={"id": f"eq.{quiz_id}"})
    return jsonify(deleted=quiz_id)


@app.post("/scores")
def save_score():
    user = telegram_user()
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("score"), int):
        abort(400)
    rows = db("POST", "scores", body={
        "user_id": user["id"], "quiz_id": data.get("quiz_id"), "score": data["score"]})
    return jsonify(rows[0]), 201
