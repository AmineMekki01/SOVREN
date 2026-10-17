"""Short-lived, bounded schema cache. Authorization must precede lookup.

Original uploads have immutable UUID storage keys. A different key/version,
parser/limit revision or inspect script produces a different cache identity.
Only successful text profiles are retained; never signed URLs or failures.
The cache is process-local and is cleared by deployment/restart.
"""

import hashlib
import json
import time
from collections import OrderedDict
from datetime import datetime

from app.core.config import settings
from app.core.execution_context import current_context
from app.core.tenant_context import get_current_tenant

TTL_SECONDS = 600
MAX_ENTRIES = 64
MAX_PROFILE_CHARS = 32000
_profiles: OrderedDict[str, tuple[float, str]] = OrderedDict()


def schema_cache_key(attachments, script):
    tenant, ctx = get_current_tenant(), current_context()
    if tenant is None or ctx is None or not ctx.user_id or not attachments:
        return None
    payload = {
        "tenant": str(tenant),
        "user": str(ctx.user_id),
        "runner": settings.sandbox_runner_url,
        "parser_limits": settings.sandbox_profile_revision,
        "script": script,
        "files": [
            {
                key: att.get(key)
                for key in (
                    "id",
                    "filename",
                    "s3_bucket",
                    "s3_key",
                    "retention_until",
                )
            }
            for att in attachments
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def cached_schema(key):
    if key is None:
        return None
    found = _profiles.get(key)
    if found is None:
        return None
    expiry, text = found
    if expiry <= time.time():
        _profiles.pop(key, None)
        return None
    _profiles.move_to_end(key)
    return text


def store_schema(key, attachments, text):
    if key is None:
        return
    expiry = time.time() + TTL_SECONDS
    for attachment in attachments:
        retention = attachment.get("retention_until")
        if retention:
            expiry = min(expiry, datetime.fromisoformat(retention).timestamp())
    if expiry <= time.time():
        return
    _profiles[key] = (expiry, text)
    _profiles.move_to_end(key)
    while len(_profiles) > MAX_ENTRIES:
        _profiles.popitem(last=False)
