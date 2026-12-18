"""Separate relay and worker command entry points for local D1 runs."""

import argparse
import os
import time
import re
from pathlib import Path
from dataclasses import asdict

from pymongo import MongoClient
from redis import Redis

from .mongo_repository import MongoRunRepository
from .redis_relay import RedisOutboxRelay
from .worker import RunWorker
from .sources import FixtureSource
from .snapshot_store import SnapshotRef, SourceSnapshotStore
from .accounting import client_from_env, submit_accounting


def snapshot_store_for(database: str) -> SourceSnapshotStore:
    if re.fullmatch(r"[A-Za-z0-9_-]+", database) is None:
        raise ValueError("unsafe database name for snapshot path")
    project_root = Path(__file__).resolve().parents[2]
    return SourceSnapshotStore(project_root / "runtime" / "source-snapshots" / database)


def audit_snapshots(mongo_uri: str, database: str) -> dict:
    mongo = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)
    try:
        records = mongo[database].source_checkpoints.find({"snapshot_ref": {"$exists": True}},
                                                           {"snapshot_ref": 1})
        refs = [SnapshotRef(**record["snapshot_ref"]) for record in records]
        audit = snapshot_store_for(database).audit(refs)
        return asdict(audit)
    finally:
        mongo.close()


def relay_once(mongo_uri: str, database: str, redis_url: str, stream: str, stream_maxlen: int = 10_000) -> int:
    mongo = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)
    redis_client = Redis.from_url(redis_url, decode_responses=True)
    try:
        repo = MongoRunRepository(mongo[database])
        repo.ensure_indexes()
        return RedisOutboxRelay(repo, redis_client, stream, stream_maxlen=stream_maxlen).dispatch_pending()
    finally:
        redis_client.close()
        mongo.close()


def worker_once(mongo_uri: str, database: str, redis_url: str, stream: str, group: str, worker_id: str,
                demo_fixture: bool = False, serves_mode: str | None = None) -> str | None:
    mongo = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)
    redis_client = Redis.from_url(redis_url, decode_responses=True)
    try:
        repo = MongoRunRepository(mongo[database])
        stage_work = (lambda run: FixtureSource().load(run.company_name)) if demo_fixture else None
        accounting_client = client_from_env()
        accounting_submitter = (lambda run, produced: submit_accounting(repo, accounting_client, run, produced)) \
            if accounting_client is not None else None
        worker = RunWorker(repo, redis_client, stream, group, worker_id, stage_work=stage_work,
                           snapshot_store=snapshot_store_for(database) if demo_fixture else None,
                           serves_mode=serves_mode, accounting_submitter=accounting_submitter)
        return worker.recover_once() or worker.process_once()
    finally:
        redis_client.close()
        mongo.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("relay", "worker"))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--demo-fixture", action="store_true",
                        help="use the explicitly labeled Hunan Yuneng demo fixture")
    parser.add_argument("--mode", choices=("live", "demo", "all"), default=None,
                        help="worker 只领取匹配 run_mode 的任务（demo-fixture 隐含 demo）；all 或省略 = 兼容旧行为")
    args = parser.parse_args()
    if args.role == "worker":
        if args.demo_fixture:
            args.mode = "demo"
        elif args.mode is None:
            args.mode = "live"
    mongo_uri = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27018/?replicaSet=rsDev")
    database = os.environ.get("MONGO_DATABASE", "risk_dev")
    redis_url = os.environ.get("REDIS_URL", "redis://127.0.0.1:6381/0")
    stream = os.environ.get("REDIS_STREAM", "risk:runs")
    stream_maxlen = int(os.environ.get("REDIS_STREAM_MAXLEN", "10000"))
    group = os.environ.get("REDIS_GROUP", "risk-workers")
    worker_id = os.environ.get("WORKER_ID", "worker-local")
    try:
        if args.role == "worker" and args.demo_fixture:
            print({"snapshot_audit": audit_snapshots(mongo_uri, database)})
        while True:
            result = relay_once(mongo_uri, database, redis_url, stream, stream_maxlen=stream_maxlen) if args.role == "relay" else worker_once(
                mongo_uri, database, redis_url, stream, group, worker_id, demo_fixture=args.demo_fixture,
                serves_mode=args.mode if args.role == "worker" else None,
            )
            if args.once:
                print(result)
                return
            time.sleep(1)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
