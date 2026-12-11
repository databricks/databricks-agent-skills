"""Content digests of skills, so that two copies of a skill can be told apart by value.

A skill's digest is `sha256:<hex>` over its files' paths and SHA-256 digests:

    sha256( for each file, sorted by path: "<path>\\0<file sha256, 64 lowercase hex>\\n" )

Paths are relative to the skill root and use `/`; each is encoded as UTF-8. The digest does not
depend on the order the files are given in, and any change to a file's bytes, to a path, or to the
set of files changes it. Any language can recompute it from a listing of path and SHA-256 pairs.
"""

import hashlib
from collections.abc import Mapping

DIGEST_PREFIX = "sha256:"


def file_sha256(content: bytes) -> str:
    """The SHA-256 of one file's bytes, as 64 lowercase hex digits."""
    return hashlib.sha256(content).hexdigest()


def skill_digest(file_hashes: Mapping[str, str]) -> str:
    """The digest of a skill, from each file's path (relative to the skill root) and its `file_sha256`."""
    hasher = hashlib.sha256()
    for path in sorted(file_hashes, key=lambda path: path.encode("utf-8")):
        hasher.update(f"{path}\0{file_hashes[path]}\n".encode("utf-8"))
    return DIGEST_PREFIX + hasher.hexdigest()


def digest_files(files: Mapping[str, bytes]) -> tuple[str, dict[str, str]]:
    """The digest of a skill given as path to content, and the `sha256:<hex>` digest of each file."""
    hashes = {path: file_sha256(content) for path, content in files.items()}
    return skill_digest(hashes), {path: DIGEST_PREFIX + hashes[path] for path in sorted(hashes)}
