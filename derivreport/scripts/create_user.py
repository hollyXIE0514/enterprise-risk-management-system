"""创建/更新用户（v8-A 鉴权用）。

用法：
    python scripts/create_user.py --username zhangsan --password 'S3cret!' --name 张三 --role reviewer
角色：reviewer（提交/编辑/审批/撤销）| auditor（只读核查）
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bcrypt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deriv_report.store.indexes import ensure_indexes
from deriv_report.store.mongo import get_db


def main() -> int:
    parser = argparse.ArgumentParser(description="创建 DerivReport 用户")
    parser.add_argument("--username", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--name", default="")
    parser.add_argument("--role", default="reviewer", choices=["reviewer", "auditor", "admin"])
    args = parser.parse_args()

    db = get_db()
    ensure_indexes(db)
    password_hash = bcrypt.hashpw(args.password.encode(), bcrypt.gensalt()).decode()
    db["dr_users"].update_one(
        {"username": args.username},
        {
            "$set": {
                "username": args.username,
                "name": args.name or args.username,
                "role": args.role,
                "active": True,
                "password_hash": password_hash,
                "user_id": f"u-{args.username}",
            }
        },
        upsert=True,
    )
    print(f"用户已写入：{args.username}（{args.name or args.username} / {args.role}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
