"""Safe backup, SHA-256 manifest verification, and isolated restore drill utility.

Designed for SQLite online backups (via sqlite3 backup API) plus encrypted
storage directories. For PostgreSQL production backups, use pg_dump/pg_restore
as documented in docs/BACKUP_AND_RECOVERY.md.

NEVER includes encryption key files (.dev_* or env secrets) inside backups.
"""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List


_SKIP_FILE_PREFIXES = (".dev_",)
_SKIP_FILE_NAMES = {".env", ".env.local", ".env.production"}


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_storage_tree(src_root: str, dst_root: str) -> int:
    copied = 0
    if not os.path.isdir(src_root):
        return copied
    for dirpath, _, filenames in os.walk(src_root):
        rel_dir = os.path.relpath(dirpath, src_root)
        target_dir = dst_root if rel_dir == "." else os.path.join(dst_root, rel_dir)
        os.makedirs(target_dir, exist_ok=True)
        for fname in filenames:
            if fname in _SKIP_FILE_NAMES or fname.startswith(_SKIP_FILE_PREFIXES):
                continue
            src_path = os.path.join(dirpath, fname)
            dst_path = os.path.join(target_dir, fname)
            shutil.copy2(src_path, dst_path)
            copied += 1
    return copied


def create_backup(
    *,
    sqlite_db_path: str,
    storage_dir: str,
    output_dir: str,
) -> Dict[str, Any]:
    if not os.path.isfile(sqlite_db_path):
        raise FileNotFoundError(f"SQLite database not found: {sqlite_db_path}")

    os.makedirs(output_dir, exist_ok=True)
    db_backup_path = os.path.join(output_dir, "database.sqlite")
    storage_backup_dir = os.path.join(output_dir, "storage")

    src_conn = sqlite3.connect(f"file:{sqlite_db_path}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(db_backup_path)
    try:
        src_conn.backup(dst_conn)
        integrity = dst_conn.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"SQLite backup integrity_check failed: {integrity}")
    finally:
        dst_conn.close()
        src_conn.close()

    files_copied = _copy_storage_tree(storage_dir, storage_backup_dir)

    entries: List[Dict[str, Any]] = []
    for dirpath, _, filenames in os.walk(output_dir):
        for fname in sorted(filenames):
            if fname == "manifest.json":
                continue
            full_path = os.path.join(dirpath, fname)
            rel_path = os.path.relpath(full_path, output_dir).replace(os.sep, "/")
            entries.append(
                {
                    "path": rel_path,
                    "size_bytes": os.path.getsize(full_path),
                    "sha256": sha256_file(full_path),
                }
            )
    entries.sort(key=lambda item: item["path"])

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "backup_type": "sqlite_online_plus_encrypted_storage",
        "storage_files_copied": files_copied,
        "key_material_included": False,
        "key_custody_reminder": (
            "Store SECRET_KEY, DATA_ENCRYPTION_KEY, DATA_ENCRYPTION_KEYS_JSON, and "
            "AUDIT_HMAC_KEY separately in an encrypted secret manager / offline vault."
        ),
        "files": entries,
    }
    manifest_path = os.path.join(output_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    return manifest


def verify_backup(backup_dir: str) -> Dict[str, Any]:
    manifest_path = os.path.join(backup_dir, "manifest.json")
    if not os.path.isfile(manifest_path):
        return {"valid": False, "errors": ["manifest.json missing"]}

    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    errors: List[str] = []
    checked = 0
    for entry in manifest.get("files", []):
        rel_path = entry["path"]
        target = os.path.normpath(os.path.join(backup_dir, rel_path))
        if not target.startswith(os.path.normpath(backup_dir) + os.sep):
            errors.append(f"Unsafe manifest path: {rel_path}")
            continue
        if not os.path.isfile(target):
            errors.append(f"Missing backup file: {rel_path}")
            continue
        actual_size = os.path.getsize(target)
        actual_sha = sha256_file(target)
        if actual_size != entry["size_bytes"] or actual_sha != entry["sha256"]:
            errors.append(f"Integrity mismatch: {rel_path}")
        checked += 1

    db_path = os.path.join(backup_dir, "database.sqlite")
    if os.path.isfile(db_path):
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            if not row or row[0] != "ok":
                errors.append(f"SQLite integrity_check failed: {row}")
        finally:
            conn.close()
    else:
        errors.append("database.sqlite missing")

    return {"valid": len(errors) == 0, "files_checked": checked, "errors": errors}


def restore_to_isolated_dir(backup_dir: str, restore_dir: str) -> Dict[str, Any]:
    check = verify_backup(backup_dir)
    if not check["valid"]:
        return {"restored": False, "verification": check}

    if os.path.exists(restore_dir) and os.listdir(restore_dir):
        raise ValueError(f"Restore target directory must be empty for safe isolated restore: {restore_dir}")

    os.makedirs(restore_dir, exist_ok=True)
    shutil.copy2(os.path.join(backup_dir, "database.sqlite"), os.path.join(restore_dir, "database.sqlite"))
    src_storage = os.path.join(backup_dir, "storage")
    if os.path.isdir(src_storage):
        shutil.copytree(src_storage, os.path.join(restore_dir, "storage"))

    return {"restored": True, "restore_dir": restore_dir, "verification": check}


def main() -> int:
    parser = argparse.ArgumentParser(description="SENTINEL ID backup, verification, and isolated restore tool.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bak = sub.add_parser("backup")
    p_bak.add_argument("--db", required=True)
    p_bak.add_argument("--storage", required=True)
    p_bak.add_argument("--out", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--backup-dir", required=True)

    p_res = sub.add_parser("restore")
    p_res.add_argument("--backup-dir", required=True)
    p_res.add_argument("--target-dir", required=True)

    args = parser.parse_args()
    if args.cmd == "backup":
        res = create_backup(sqlite_db_path=args.db, storage_dir=args.storage, output_dir=args.out)
        print(json.dumps(res, indent=2))
        return 0
    if args.cmd == "verify":
        res = verify_backup(args.backup_dir)
        print(json.dumps(res, indent=2))
        return 0 if res["valid"] else 1
    res = restore_to_isolated_dir(args.backup_dir, args.target_dir)
    print(json.dumps(res, indent=2))
    return 0 if res["restored"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
