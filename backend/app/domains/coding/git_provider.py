"""Git host API access; credentials never enter a coding workspace."""
import hashlib
import json
import re
from urllib.parse import quote, urlsplit

import httpx

from app.core.public_https import PublicHTTPSAsyncTransport, validate_public_https_url

MAX_ARCHIVE_BYTES = 25 * 1024 * 1024


def normalize_git_config(value):
    config = dict(value or {})
    if set(config) - {'provider', 'base_url', 'repository', 'default_branch', 'enabled'}:
        raise ValueError('Unsupported Git connector setting.')
    provider = config.get('provider', 'gitlab')
    if provider not in {'github', 'gitlab'}:
        raise ValueError('Git provider must be github or gitlab.')
    base = config.get('base_url', 'https://github.com' if provider == 'github' else 'https://gitlab.com')
    host = validate_public_https_url(base)
    parsed = urlsplit(base)
    if parsed.path not in {'', '/'} or parsed.query or parsed.fragment:
        raise ValueError('Git host must be an HTTPS origin without a path.')
    if provider == 'github' and host != 'github.com':
        raise ValueError('GitHub connections currently support github.com. Use GitLab for a public self-hosted GitLab origin.')
    repository = config.get('repository', '')
    if not isinstance(repository, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+', repository) or any(part in {'.', '..'} for part in repository.split('/')):
        raise ValueError('Repository must be a namespace/name path.')
    if provider == 'github' and len(repository.split('/')) != 2:
        raise ValueError('GitHub repositories use owner/name.')
    branch = config.get('default_branch', 'main')
    if not isinstance(branch, str) or not re.fullmatch(r'[A-Za-z0-9_./-]{1,200}', branch) or '..' in branch or branch.startswith(('/', '-')):
        raise ValueError('Invalid default branch.')
    enabled = config.get('enabled', True)
    if not isinstance(enabled, bool):
        raise ValueError('enabled must be a boolean.')
    return {'provider': provider, 'base_url': base.rstrip('/'), 'repository': repository, 'default_branch': branch, 'enabled': enabled}


def binding_hash(connector):
    from app.models.coding_workspace import PersonalCodingRepository
    identity = ['personal', str(connector.id)] if isinstance(connector, PersonalCodingRepository) else str(connector.secret_id)
    config = connector.config if connector.config.get('provider') == 'local' else normalize_git_config(connector.config)
    return hashlib.sha256(json.dumps([config, identity], sort_keys=True).encode()).hexdigest()


class GitProvider:
    def __init__(self, config, credentials):
        self.config = normalize_git_config(config)
        token = credentials.get('token', '')
        if not isinstance(token, str) or len(token) > 4000 or '\n' in token or '\r' in token:
            raise ValueError('Invalid Git credential.')
        self.headers = {'Accept': 'application/json'}
        if token:
            self.headers['Authorization'] = f'Bearer {token}'
        repo = self.config['repository']
        self.api = f'https://api.github.com/repos/{repo}' if self.config['provider'] == 'github' else f"{self.config['base_url']}/api/v4/projects/{quote(repo, safe='')}"

    async def request(self, method, url, *, data=None, binary=False, redirects=0):
        host = validate_public_https_url(url)
        # API responses are never returned raw to users: they may contain
        # signed archive locations or provider-specific credential details.
        async with httpx.AsyncClient(transport=PublicHTTPSAsyncTransport(host), timeout=60, follow_redirects=False, trust_env=False) as client:
            async with client.stream(method, url, headers=self.headers, json=data) as response:
                if response.status_code in {301, 302, 303, 307, 308} and binary and redirects == 0:
                    destination = response.headers.get('location', '')
                    if self.config['provider'] != 'github' or urlsplit(destination).hostname != 'codeload.github.com':
                        raise ValueError('Unapproved Git archive redirect.')
                    # Codeload URLs returned by the API carry their own auth;
                    # do not forward the API bearer token to another origin.
                    clean = GitProvider(self.config, {})
                    return await clean.request('GET', destination, binary=True, redirects=1)
                if not response.is_success:
                    raise ValueError(f'Git provider returned HTTP {response.status_code}. Check repository access and branch configuration.')
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > (MAX_ARCHIVE_BYTES if binary else 5 * 1024 * 1024):
                        raise ValueError('Git provider response exceeds its size limit.')
                    chunks.append(chunk)
                raw = b''.join(chunks)
                return raw if binary else json.loads(raw)

    async def resolve_commit(self, branch):
        if self.config['provider'] == 'github':
            commit = await self.request('GET', f'{self.api}/commits/{quote(branch, safe="")}')
            sha = commit['sha']
        else:
            commit = await self.request('GET', f'{self.api}/repository/commits/{quote(branch, safe="")}')
            sha = commit['id']
        if not re.fullmatch(r'[a-fA-F0-9]{40,64}', sha):
            raise ValueError('Git provider returned an invalid commit identifier.')
        return sha

    async def snapshot(self, branch):
        sha = await self.resolve_commit(branch)
        url = f'{self.api}/tarball/{sha}' if self.config['provider'] == 'github' else f'{self.api}/repository/archive.tar.gz?sha={quote(sha, safe="")}'
        archive = await self.request('GET', url, binary=True)
        return sha, archive

    async def publish(self, workspace, changes, title, description):
        """Create one review branch/commit and PR/MR. Reconcile by unique branch.

        Every externally visible commit carries the exact reviewed revision.
        Reusing a branch with another revision fails instead of overwriting it.
        """
        branch = workspace.working_branch
        revision = changes['revision']
        marker = f'Sovren workspace {workspace.id}; revision {revision}'
        message = title + '\n\n' + marker
        if self.config['provider'] == 'github':
            # Existing PR lookup makes retry after a lost response harmless.
            prs = await self.request('GET', f'{self.api}/pulls?state=all&head={quote(self.config["repository"].split("/")[0] + ":" + branch, safe="")}' )
            if prs:
                if marker not in (prs[0].get('body') or ''):
                    raise ValueError('An existing review request belongs to another revision. Inspect it before publishing.')
                return self.review_url(prs[0]['html_url'])
            source = await self.request('GET', f'{self.api}/git/commits/{workspace.base_commit}')
            tree = []
            for file in changes['files']:
                entry = {'path': file['path'], 'mode': file.get('mode', '100644'), 'type': 'blob', 'sha': None}
                if file['status'] != 'deleted':
                    blob = await self.request('POST', f'{self.api}/git/blobs', data={'encoding': 'base64', 'content': file['content']})
                    entry['sha'] = blob['sha']
                tree.append(entry)
            new_tree = await self.request('POST', f'{self.api}/git/trees', data={'base_tree': source['tree']['sha'], 'tree': tree})
            commit = await self.request('POST', f'{self.api}/git/commits', data={'message': message, 'tree': new_tree['sha'], 'parents': [workspace.base_commit]})
            # A retry can find a branch created before an interrupted response.
            refs = await self.request('GET', f'{self.api}/git/matching-refs/heads/{quote(branch, safe="")}')
            if refs:
                existing = await self.request('GET', f'{self.api}/git/commits/{refs[0]["object"]["sha"]}')
                if marker not in existing['message']:
                    raise ValueError('The review branch already contains different work. Inspect it before continuing.')
            else:
                await self.request('POST', f'{self.api}/git/refs', data={'ref': 'refs/heads/' + branch, 'sha': commit['sha']})
            result = await self.request('POST', f'{self.api}/pulls', data={'title': title, 'body': description + '\n\n' + marker, 'head': branch, 'base': workspace.base_branch, 'draft': True})
            return self.review_url(result['html_url'])
        mrs = await self.request('GET', f'{self.api}/merge_requests?scope=all&source_branch={quote(branch, safe="")}')
        if mrs:
            if marker not in (mrs[0].get('description') or ''):
                raise ValueError('An existing review request belongs to another revision. Inspect it before publishing.')
            return self.review_url(mrs[0]['web_url'])
        branches = await self.request('GET', f'{self.api}/repository/branches?search={quote("^" + branch + "$", safe="")}')
        if branches:
            if marker not in branches[0]['commit']['message']:
                raise ValueError('The review branch already contains different work. Inspect it before continuing.')
        else:
            actions = [{'action': {'added': 'create', 'modified': 'update', 'deleted': 'delete'}[file['status']], 'file_path': file['path'], **({'content': file['content'], 'encoding': 'base64', 'execute_filemode': file.get('mode') == '100755'} if file['status'] != 'deleted' else {})} for file in changes['files']]
            await self.request('POST', f'{self.api}/repository/commits', data={'branch': branch, 'start_sha': workspace.base_commit, 'commit_message': message, 'actions': actions})
        result = await self.request('POST', f'{self.api}/merge_requests', data={'source_branch': branch, 'target_branch': workspace.base_branch, 'title': 'Draft: ' + title, 'description': description + '\n\n' + marker})
        return self.review_url(result['web_url'])


    def review_url(self, value):
        prefix = self.config['base_url'] + '/' + self.config['repository']
        suffix = '/pull/' if self.config['provider'] == 'github' else '/-/merge_requests/'
        if not isinstance(value, str) or not re.fullmatch(re.escape(prefix + suffix) + r'[0-9]+', value):
            raise ValueError('Git provider returned an unexpected review URL.')
        return value
