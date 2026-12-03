"""Refuse production code delivery outside freshly verified canonical master."""
import argparse
import hashlib
import io
import json
from pathlib import Path
from pathlib import PurePosixPath
import re
import subprocess
import tarfile


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                            text=True, timeout=60)
    if result.returncode:
        raise ValueError("GIT_SOURCE_CHECK_FAILED")
    return result.stdout.strip()


def require_canonical(repo, candidate):
    if not re.fullmatch(r"[0-9a-f]{40}", candidate):
        raise ValueError("EXACT_COMMIT_REQUIRED")
    commit = git(repo, "rev-parse", "--verify", candidate + "^{commit}")
    canonical = git(repo, "rev-parse", "refs/remotes/origin/master")
    remote = git(repo, "ls-remote", "--exit-code", "origin", "refs/heads/master")
    if not remote or remote.split()[0] != canonical:
        raise ValueError("CANONICAL_REF_STALE_FETCH_ORIGIN_FIRST")
    result = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor",
                             commit, canonical], capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError("REFUSE_NONCANONICAL_CODE_DEPLOYMENT")
    return commit


def require_inventory(repo, commit, inventory):
    """Bind archive delivery to the complete committed application inventory."""
    files = inventory.get("source_files")
    if inventory.get("canonical_commit") != commit or not isinstance(files, dict) or not files:
        raise ValueError("EXACT_CANONICAL_SOURCE_INVENTORY_REQUIRED")
    for name, digest in files.items():
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("INVALID_SOURCE_INVENTORY")
    result = subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false", "archive", "--format=tar", commit,
                             "--", *files], capture_output=True, timeout=60)
    if result.returncode:
        raise ValueError("COMMITTED_SOURCE_MISSING")
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
        for name, digest in files.items():
            try:
                stream = archive.extractfile(name)
                if stream is None or hashlib.sha256(stream.read()).hexdigest() != digest:
                    raise ValueError("RELEASE_SOURCE_NOT_CANONICAL: " + name)
            except KeyError:
                raise ValueError("COMMITTED_SOURCE_MISSING: " + name) from None
    return len(files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--inventory", type=Path)
    args = parser.parse_args()
    commit = require_canonical(args.repo, args.commit)
    if args.inventory:
        require_inventory(args.repo, commit, json.loads(args.inventory.read_text(encoding="utf-8")))
    print("PRODUCTION SOURCE CONTINUITY: PASS " + commit)
