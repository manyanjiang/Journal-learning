"""Personal password hash for the parameter-research module. Never store plaintext."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import os
import secrets
import sys

from .store import load, save

ITERATIONS = 120_000


def hash_password(password: str, salt: str | None = None) -> dict:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS).hex()
    return {"configured": True, "algo": "pbkdf2-sha256", "iterations": ITERATIONS, "salt": salt, "hash": digest}


def public_gate() -> dict:
    data = load("gate.json", {"configured": False})
    if not data.get("configured"):
        return {"configured": False}
    return {
        "configured": True,
        "algo": data.get("algo") or "pbkdf2-sha256",
        "iterations": int(data.get("iterations") or ITERATIONS),
        "salt": data.get("salt") or "",
        "hash": data.get("hash") or "",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set the personal password for 参数研究")
    parser.add_argument("--from-env", action="store_true", help="Read CEPE_PARAMS_PASSWORD from the environment")
    args = parser.parse_args(argv)
    if args.from_env:
        password = os.environ.get("CEPE_PARAMS_PASSWORD", "")
    else:
        password = getpass.getpass("设置参数研究入口密码: ")
        confirm = getpass.getpass("再输入一次: ")
        if password != confirm:
            print("两次输入不一致", file=sys.stderr)
            return 1
    if len(password) < 8:
        print("密码至少 8 位", file=sys.stderr)
        return 1
    save("gate.json", hash_password(password))
    print("已写入 state/params/gate.json（仅哈希，不含明文）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
