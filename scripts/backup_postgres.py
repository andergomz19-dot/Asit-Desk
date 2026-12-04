"""Logical backup of ASIT DESK, encrypted before it leaves the runner."""
import argparse
import datetime
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlsplit, unquote, parse_qs

IMAGE = "postgres:18"
PG_KEYS = ("PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE",
           "PGSSLMODE", "PGSSLROOTCERT", "PGCONNECT_TIMEOUT")

def required(key):
    value = os.environ.get(key, "").strip()
    if not value:
        raise ValueError("Missing configuration: " + key)
    return value

def execute(args, *, env=None, source=None, destination=None):
    # Production errors are not printed into the public repository logs.
    with tempfile.TemporaryFile() as errors:
        result = subprocess.run(args, env=env, stdin=source, stdout=destination,
                                stderr=errors, check=False)
        if result.returncode:
            raise RuntimeError("Command failed: " + args[0] + " (exit " + str(result.returncode) + ")")

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def connection(work, test):
    try:
        url = urlsplit(required("ASIT_BACKUP_DATABASE_URL"))
        options = parse_qs(url.query)
        if url.scheme not in ("postgres", "postgresql") or not url.hostname or not url.username or not url.password or not url.path.strip("/") or url.fragment or set(options) - {"sslmode"}:
            raise ValueError()
        if test and url.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError()
        settings = dict(PGHOST=url.hostname, PGPORT=str(url.port or 5432),
                        PGUSER=unquote(url.username), PGPASSWORD=unquote(url.password),
                        PGDATABASE=unquote(url.path[1:]), PGCONNECT_TIMEOUT="20",
                        PGSSLMODE="disable" if test else "verify-ca",
                        PGSSLROOTCERT="/backup-ca.pem")
    except (ValueError, TypeError):
        raise ValueError("Invalid database URL. Use a PostgreSQL URI without extra connection parameters.") from None
    args = ["docker", "run", "--rm", "--network", "host", "-i"]
    for key in PG_KEYS:
        args += ["--env", key]
    if not test:
        ca = work / "ca.pem"
        ca.write_text(required("ASIT_BACKUP_DB_CA") + "\n", encoding="utf-8")
        ca.chmod(0o600)
        args += ["--mount", "type=bind,src=" + str(ca) + ",dst=/backup-ca.pem,readonly"]
    return args + [IMAGE], dict(os.environ, **settings)

def backup(output, test):
    recipient = required("ASIT_BACKUP_AGE_RECIPIENT")
    if not recipient.startswith("age1") or any(c.isspace() for c in recipient):
        raise ValueError("Configure an age public recipient (age1...). Never store the private key in GitHub.")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    encrypted = output / ("asitdesk-" + stamp + ".dump.age")
    if encrypted.exists():
        raise ValueError("Backup already exists")
    with tempfile.TemporaryDirectory(prefix="asit-backup-") as tmp:
        work = Path(tmp)
        command, env = connection(work, test)
        raw = work / "database.dump"
        with raw.open("wb") as stream:
            execute(command + ["pg_dump", "--format=custom", "--compress=6", "--lock-wait-timeout=30s"],
                    env=env, destination=stream)
        if raw.stat().st_size == 0:
            raise RuntimeError("Empty database archive")
        with raw.open("rb") as stream:
            execute(command + ["pg_restore", "--list"], env=env, source=stream, destination=subprocess.DEVNULL)
        with raw.open("rb") as stream:
            execute(command + ["pg_restore", "--file=/dev/null"], env=env, source=stream, destination=subprocess.DEVNULL)
        execute(["age", "--encrypt", "--recipient", recipient, "--output", str(encrypted), str(raw)])
        if encrypted.stat().st_size == 0:
            raise RuntimeError("Empty encrypted archive")
    checksum = encrypted.with_suffix(encrypted.suffix + ".sha256")
    checksum.write_text(digest(encrypted) + "  " + encrypted.name + "\n", encoding="ascii")
    print("Encrypted backup created; archive structure verified.")

def upload(output):
    bucket = required("ASIT_BACKUP_BUCKET")
    endpoint = required("ASIT_BACKUP_S3_ENDPOINT")
    url = urlsplit(endpoint)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("A private HTTPS S3 endpoint is required.")
    if "/" in bucket or any(c.isspace() for c in bucket):
        raise ValueError("Invalid bucket")
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_DEFAULT_REGION"):
        required(key)
    files = list(output.glob("*.dump.age"))
    if len(files) != 1:
        raise RuntimeError("Expected one encrypted archive")
    encrypted = files[0]
    checksum = encrypted.with_suffix(encrypted.suffix + ".sha256")
    base = ["aws", "--endpoint-url", endpoint, "s3", "cp"]
    dest = "s3://" + bucket + "/asitdesk/daily/"
    for path in (encrypted, checksum):
        execute(base + [str(path), dest + path.name, "--only-show-errors"], destination=subprocess.DEVNULL)
    # Read the encrypted object back to verify transmission, not just upload status.
    with tempfile.TemporaryDirectory(prefix="asit-verify-") as tmp:
        received = Path(tmp) / "received.age"
        execute(base + [dest + encrypted.name, str(received), "--only-show-errors"], destination=subprocess.DEVNULL)
        if digest(received) != digest(encrypted):
            raise RuntimeError("Remote encrypted backup checksum mismatch")
    print("Private backup upload and remote SHA-256 verification completed.")

if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args()
    if args.test and args.upload:
        parser.error("Synthetic tests cannot upload")
    try:
        backup(args.output, args.test)
        if args.upload:
            upload(args.output)
    except (ValueError, RuntimeError, OSError) as exc:
        # Avoid displaying paths or exception payloads that may contain credentials.
        print(str(exc) if isinstance(exc, (ValueError, RuntimeError)) else "Backup I/O error")
        raise SystemExit(1) from None
