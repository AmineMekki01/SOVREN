"""Bounded text bundles, immutable revision snapshots and lazy resource lookup."""
import hashlib
import json
import re
from pathlib import PurePosixPath

import yaml
from fastapi import HTTPException

MAX_BUNDLE_BYTES = 256_000
MAX_FILE_BYTES = 64_000


def validate_bundle(files):
    total = 0
    for path, content in files.items():
        parts = PurePosixPath(path).parts
        if (not parts or path != PurePosixPath(path).as_posix() or path.startswith("/")
                or any(part in {".", "..", ".git"} for part in parts)
                or not re.fullmatch(r"[A-Za-z0-9_. /-]+", path) or "\x00" in content):
            raise HTTPException(422, "Bundle files must use safe relative paths and UTF-8 text.")
        size = len(content.encode())
        total += size
        if size > MAX_FILE_BYTES or total > MAX_BUNDLE_BYTES:
            raise HTTPException(422, "Bundle exceeds the 64 KB file or 256 KB total limit.")
    skill = files.get("SKILL.md", "")
    match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)(.*)\Z", skill, re.S)
    if not match:
        raise HTTPException(422, "SKILL.md requires YAML frontmatter with name and description.")
    # Restrict YAML complexity before loading; skill metadata is small scalar data.
    if len(match[1].encode()) > 8000 or re.search(r"(^|\s)[&*!]", match[1]):
        raise HTTPException(422, "Skill metadata must contain plain scalar values without YAML tags or aliases.")
    try:
        metadata = yaml.safe_load(match[1])
    except yaml.YAMLError as exc:
        raise HTTPException(422, "Invalid skill metadata.") from exc
    if not isinstance(metadata, dict):
        raise HTTPException(422, "Skill metadata must be an object.")
    name, description = metadata.get("name"), metadata.get("description")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) > 100:
        raise HTTPException(422, "Skill names use lowercase words separated by hyphens, up to 100 characters.")
    if not isinstance(description, str) or not 1 <= len(description.strip()) <= 2000:
        raise HTTPException(422, "A skill needs a description of 1–2000 characters.")
    return {"name": name, "description": description.strip(), "content": match[2].strip(),
            "resources": {path: text for path, text in files.items() if path != "SKILL.md"}}


def skill_snapshot(skill, revision=None):
    current = {key: getattr(skill, key) for key in ("name", "description", "content", "source")}
    current.update(revision=skill.revision or 1, resources=skill.resources or {})
    if revision is None or revision == current["revision"]:
        return current
    found = next((item for item in (skill.revision_history or []) if item["revision"] == revision), None)
    if found is None:
        raise HTTPException(422, "Skill revision does not exist.")
    return dict(found)


def bundle_digest(value):
    return hashlib.sha256(json.dumps({key: value.get(key) for key in (
        "name", "description", "content", "resources", "source",
    )}, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def publish_revision(skill, changes):
    if len(skill.revision_history or []) >= 99:
        raise HTTPException(422, "This skill has reached its 100 revision limit. Create a new skill.")
    skill.revision_history = [*(skill.revision_history or []), skill_snapshot(skill)]
    skill.revision = (skill.revision or 1) + 1
    for key, value in changes.items():
        if key in {"name", "description", "content", "resources", "source"}:
            setattr(skill, key, value)


def runtime_skill(skill, revision=None):
    value = skill_snapshot(skill, revision)
    # Legacy text-only skills retain their existing graph fingerprint shape.
    if skill.source is None and not skill.revision_history and not skill.resources:
        return {key: value[key] for key in ("name", "description", "content")}
    return {**value, "id": str(skill.id), "digest": bundle_digest(value)}
