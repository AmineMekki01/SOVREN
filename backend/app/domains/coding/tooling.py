"""Read-only tooling facts, never a dependency solver or executable advice."""
import json
import re
import tomllib
from pathlib import PurePosixPath

from app.domains.coding.activity import public_text

NODE_TEST_TOOLS = {'vitest', 'jest', '@jest/core', 'mocha', 'ava', 'tape', 'uvu',
                   '@playwright/test', 'playwright', 'cypress', 'react-scripts'}
NODE_LOCKS = {'package-lock.json': 'npm', 'npm-shrinkwrap.json': 'npm',
              'pnpm-lock.yaml': 'pnpm', 'yarn.lock': 'yarn', 'bun.lock': 'bun', 'bun.lockb': 'bun'}
PYTHON_LOCKS = {'uv.lock': 'uv', 'poetry.lock': 'poetry', 'Pipfile.lock': 'pipenv'}


def _strings(value, *, limit=200):
    if not isinstance(value, dict):
        return {}
    return {public_text(key, 160): public_text(item, 240)
            for key, item in list(value.items())[:limit] if isinstance(key, str) and isinstance(item, str)}


def summarize_tooling(raw: dict) -> dict:
    """Both executors return the same bounded metadata-file protocol.

    Fields omitted here (script bodies, registry config, arbitrary package
    metadata) do not enter the model's inventory. Full manifests remain
    available through the ordinary authorized read tool when necessary.
    """
    if isinstance(raw, dict) and raw.get('error'):
        return raw
    if not isinstance(raw, dict) or not isinstance(raw.get('files'), list) or not isinstance(raw.get('cwd'), str):
        return {'error': 'Tooling inventory is unavailable. Inspect manifests with read before changing dependencies.',
                'error_code': 'tooling_unavailable'}
    issues = list(raw.get('issues') or [])[:32]
    if len(raw['files']) > 256:
        issues.append({'code': 'inventory_files_truncated'})
    manifests, runtime, markers = [], [], []
    for entry in raw['files'][:256]:
        if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
            issues.append({'code': 'invalid_metadata_entry'})
            continue
        path = entry['path']
        name = PurePosixPath(path).name
        if name not in {'package.json', 'pyproject.toml', '.nvmrc', '.node-version', '.python-version'}:
            markers.append({'path': path})
            continue
        content = entry.get('content')
        if not isinstance(content, str):
            issues.append({'path': path, 'code': 'content_unavailable'})
            continue
        if name.startswith('.'):
            runtime.append({'path': path, 'value': public_text(content.strip(), 128), 'sha256': entry.get('sha256')})
            continue
        try:
            value = json.loads(content) if name == 'package.json' else tomllib.loads(content)
            if not isinstance(value, dict):
                raise ValueError('Manifest must be an object')
        except (ValueError, TypeError):
            issues.append({'path': path, 'code': 'invalid_manifest'})
            continue
        item = {'path': path, 'sha256': entry.get('sha256'), 'ecosystem': 'node' if name == 'package.json' else 'python'}
        if name == 'package.json':
            for field in ('scripts', 'engines', 'dependencies', 'devDependencies', 'peerDependencies', 'optionalDependencies'):
                declarations = value.get(field, {})
                if (not isinstance(declarations, dict)
                        or any(not isinstance(key, str) or not isinstance(spec, str) for key, spec in declarations.items())):
                    issues.append({'path': path, 'code': 'invalid_' + field})
                elif any(len(key) > 160 or (field != 'scripts' and len(spec) > 240) for key, spec in declarations.items()):
                    issues.append({'path': path, 'code': 'declaration_value_truncated'})
            if isinstance(value.get('scripts'), dict) and len(value['scripts']) > 100:
                issues.append({'path': path, 'code': 'script_list_truncated'})
            item.update(name=public_text(value.get('name'), 160), package_manager=public_text(value.get('packageManager'), 160),
                        engines=_strings(value.get('engines')), scripts=sorted(_strings(value.get('scripts'), limit=100)))
            dependencies = {}
            for group in ('dependencies', 'devDependencies', 'peerDependencies', 'optionalDependencies'):
                declarations = value.get(group, {})
                item[group] = _strings(declarations)
                if isinstance(declarations, dict) and len(declarations) > 200:
                    issues.append({'path': path, 'code': 'dependency_list_truncated'})
                dependencies.update(item[group])
            item['existing_test_tools'] = sorted(NODE_TEST_TOOLS & dependencies.keys())
            item['additional_constraint_fields'] = [field for field in ('devEngines', 'overrides', 'resolutions', 'pnpm', 'peerDependenciesMeta') if field in value]
            workspace = value.get('workspaces')
            patterns = workspace.get('packages') if isinstance(workspace, dict) else workspace
            if isinstance(patterns, list):
                if len(patterns) > 50 or any(not isinstance(pattern, str) or len(pattern) > 200 for pattern in patterns):
                    issues.append({'path': path, 'code': 'workspace_patterns_truncated'})
                item['workspace_patterns'] = [public_text(pattern, 200) for pattern in patterns[:50] if isinstance(pattern, str)]
        else:
            project, tool = value.get('project', {}), value.get('tool', {})
            if not isinstance(project, dict) or not isinstance(tool, dict):
                issues.append({'path': path, 'code': 'invalid_manifest'})
                continue
            groups = value.get('dependency-groups', {})
            optional = project.get('optional-dependencies', {})
            if (not isinstance(project.get('dependencies', []), list) or not isinstance(groups, dict)
                    or not isinstance(optional, dict) or not isinstance(project.get('requires-python', ''), str)):
                issues.append({'path': path, 'code': 'invalid_python_dependencies'})
            declarations = list(project.get('dependencies', [])) if isinstance(project.get('dependencies', []), list) else []
            for source in (groups, optional):
                if isinstance(source, dict):
                    for values in source.values():
                        if isinstance(values, list):
                            declarations.extend(values)
            poetry = tool.get('poetry', {})
            poetry_python = ''
            if isinstance(poetry, dict):
                if isinstance(poetry.get('dependencies'), dict):
                    poetry_python = poetry['dependencies'].get('python', '')
                for key in ('dependencies', 'dev-dependencies'):
                    if isinstance(poetry.get(key), dict):
                        declarations.extend(poetry[key].keys())
                if isinstance(poetry.get('group'), dict):
                    for group in poetry['group'].values():
                        if isinstance(group, dict) and isinstance(group.get('dependencies'), dict):
                            declarations.extend(group['dependencies'].keys())
            if len(declarations) > 200 or any(isinstance(dependency, str) and len(dependency) > 240 for dependency in declarations):
                issues.append({'path': path, 'code': 'dependency_list_truncated'})
            declarations = [public_text(dependency, 240) for dependency in declarations[:200] if isinstance(dependency, str)]
            names = {re.split(r'[\s\[<>=!~;@]', dependency, maxsplit=1)[0].lower().replace('_', '-') for dependency in declarations}
            item.update(requires_python=public_text(project.get('requires-python') or poetry_python, 160), dependencies=declarations,
                        existing_test_tools=sorted(names & {'pytest', 'tox', 'nox', 'hypothesis'}),
                        pytest_configured=isinstance(tool.get('pytest'), dict))
        manifests.append(item)

    # Executors enumerate nearest directory first. Keep ancestor facts visible,
    # but do not invent workspace membership or inherit an unrelated manager.
    nearest_node = next((item for item in manifests if item['ecosystem'] == 'node'), None)
    manager = {'status': 'unknown', 'name': None}
    if nearest_node:
        directory = str(PurePosixPath(nearest_node['path']).parent)
        locks = sorted({NODE_LOCKS[PurePosixPath(item['path']).name] for item in markers
                        if str(PurePosixPath(item['path']).parent) == directory and PurePosixPath(item['path']).name in NODE_LOCKS})
        declared = nearest_node['package_manager']
        match = re.fullmatch(r'(npm|pnpm|yarn|bun)@([^\s]+)', declared)
        candidates = sorted(set(locks) | ({match[1]} if match else set()))
        if len(candidates) > 1:
            manager = {'status': 'conflict', 'name': None, 'candidates': candidates}
        elif declared and not match:
            manager = {'status': 'unknown_declaration', 'name': None}
        elif match:
            manager = {'status': 'declared', 'name': match[1], 'version': match[2]}
        elif locks:
            manager = {'status': 'lockfile', 'name': locks[0]}
        manager['directory'] = directory
    if issues or raw.get('truncated'):
        manager = {'status': 'incomplete', 'name': None, 'observed': manager}
    result = {'cwd': raw['cwd'], 'manifests': manifests, 'package_manager': manager,
            'runtime_files': runtime, 'metadata_files': markers, 'issues': issues[:32],
            'incomplete': bool(issues or raw.get('truncated')), 'compatibility': 'not_checked',
            'installed_dependencies': 'not_checked',
            'python_manager_candidates': sorted({PYTHON_LOCKS[PurePosixPath(item['path']).name] for item in markers
                                                 if PurePosixPath(item['path']).name in PYTHON_LOCKS})}
    if len(json.dumps(result, ensure_ascii=False).encode()) > 32_000:
        return {'error': 'Tooling inventory exceeds its output budget. Read the specific project manifest and lockfile before changing dependencies.',
                'error_code': 'tooling_limit', 'cwd': raw['cwd'], 'compatibility': 'not_checked'}
    return result
