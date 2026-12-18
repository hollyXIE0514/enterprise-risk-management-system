"""store/mongo.py：MongoDB 连接（M2 业务/审计文档层）。"""

from __future__ import annotations

import os

from pymongo import MongoClient

DEFAULT_URL = os.environ.get(
    "MONGO_URL", "mongodb://127.0.0.1:27017/?directConnection=true"
)
DEFAULT_DB = os.environ.get("MONGO_DB", "derivreport")


def get_client(url: str = DEFAULT_URL) -> MongoClient:
    return MongoClient(url)


def get_db(url: str = DEFAULT_URL, db_name: str = DEFAULT_DB):
    return get_client(url)[db_name]
