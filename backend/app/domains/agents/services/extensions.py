"""Resolve approved extensions into existing tenant-controlled capabilities."""
import hashlib
import json

from fastapi import HTTPException


def manifest_digest(manifest):
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def effective_extensions(bindings, catalogue, definitions, base_tools):
    tools, denied, active = set(base_tools or []), set(), []
    for binding in bindings or []:
        extension = catalogue.get(binding['slug'] + '@' + binding['version'])
        if not extension or not extension['enabled'] or extension['digest'] != binding['digest']:
            raise HTTPException(409, 'An assigned extension was revoked or changed. Review the agent extensions before continuing.')
        manifest = extension['manifest']
        for slug, handler in binding['tools'].items():
            definition = definitions.get(slug)
            if not definition or definition['handler_key'] != handler or handler not in manifest['handlers']:
                raise HTTPException(409, 'An extension tool binding changed or was disabled. Review its assignment.')
            tools.add(slug)
        denied.update(manifest.get('deny_handlers') or [])
        active.append({'slug': binding['slug'], 'version': binding['version'], 'digest': binding['digest'],
                       'audit_tools': manifest.get('audit_tools', True)})
    tools = sorted(slug for slug in tools if definitions.get(slug, {}).get('handler_key', slug) not in denied)
    return tools, {'active': active, 'deny_handlers': sorted(denied)}
