import json
import os
from pymongo import MongoClient

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
_client = None
_db = None


def _load_json(filename):
    with open(os.path.join(DATA_DIR, filename), encoding="utf-8") as f:
        return json.load(f)


def get_db():
    global _client, _db
    if _db is None:
        uri = os.getenv("MONGO_URI", "mongodb://localhost:27017/gapsync")
        db_name = os.getenv("MONGO_DB", "gapsync")
        _client = MongoClient(uri)
        _db = _client[db_name]
        _ensure_indexes_and_seed(_db)
    return _db


def _ensure_indexes_and_seed(db):
    db.users.create_index("username", unique=True)
    db.syllabi.create_index("username", unique=True)
    db.user_progress.create_index("username", unique=True)

    if db.jobs.count_documents({}) == 0:
        jobs = _load_json("jobs.json")
        if jobs:
            db.jobs.insert_many(jobs)

    if db.topics.count_documents({}) == 0:
        topics = _load_json("topics.json")
        if topics:
            db.topics.insert_many(topics)

    if db.fallback.count_documents({"_id": "default"}) == 0:
        db.fallback.insert_one({"_id": "default", "roles": _load_json("fallback.json")})

    if db.default_syllabus.count_documents({"_id": "default"}) == 0:
        db.default_syllabus.insert_one({"_id": "default", **_load_json("syllabus.json")})