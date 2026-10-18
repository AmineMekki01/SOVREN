"""Execute real harness discovery/instruction operations on temporary repos."""
import json
from pathlib import Path
import subprocess
import unittest

import test_file_operations
from test_file_operations import operations
from repository_context import glob_filter


class RepositoryContextTests(unittest.TestCase):
    def setUp(self):
        test_file_operations.FileOperationTests.setUp(self)
        self.project = json.loads((Path(__file__).parent / 'fixtures' / 'discovery-project.json').read_text())
        for name, content in self.project['files'].items():
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content)
        for args in [['init', '-b', 'main'], ['add', '.']]:
            subprocess.run(['git', *args], cwd=self.root, check=True, capture_output=True)

    def guarded(self, action, **body):
        return operations.operate({'operation': 'repository_v1', 'action': action, 'instruction_digest': '', **body})

    def test_globs_do_not_backtrack_and_handle_unicode_filenames(self):
        self.assertFalse(glob_filter('*a' * 90 + 'b')('a' * 1000))
        self.assertTrue(glob_filter('?.ts')('😀.ts'))
        self.assertTrue(glob_filter('**/test?.ts')('a/b/test1.ts'))
        self.assertFalse(glob_filter('src/*.ts')('src/nested/file.ts'))

    def test_scoped_glob_and_literal_search_pagination(self):
        for case in self.project['glob_cases']:
            result = operations.operate({'operation': 'list', 'path': 'frontend/src', 'glob': case['pattern']})
            self.assertEqual(result['files'], ['frontend/src/' + name for name in case['names']])
        cursor, matches = '', []
        while True:
            result = operations.operate({'operation': 'search', 'path': './frontend/src/', 'glob': '**/*.ts', 'query': 'VALIDATOR', 'page_size': 1, 'cursor': cursor})
            matches.extend((row['path'], row['line']) for row in result['matches'])
            cursor = result['next_cursor']
            if not cursor:
                break
        self.assertEqual(matches, [('frontend/src/alpha.ts', 1), ('frontend/src/alpha.ts', 2), ('frontend/src/nested/beta.ts', 1)])

    def test_later_files_and_cursor_changes(self):
        (self.root / 'many').mkdir()
        for index in range(1005):
            (self.root / f'many/{index:04}.ts').write_text('needle')
        cursor, results = '', []
        while True:
            page = operations.operate({'operation': 'list', 'path': 'many', 'page_size': 200, 'cursor': cursor})
            results.extend(page['files'])
            cursor = page['next_cursor']
            if not cursor:
                break
        self.assertEqual(len(results), 1005)
        self.assertEqual(results[-1], 'many/1004.ts')
        body = {'operation': 'search', 'path': 'frontend/src', 'query': 'validator', 'page_size': 1}
        first = operations.operate(body)
        self.assertEqual(operations.operate({**body, 'cursor': first['next_cursor'], 'query': 'other'})['error_code'], 'cursor_stale')
        (self.root / 'frontend/src/alpha.ts').write_text('changed validator')
        self.assertEqual(operations.operate({**body, 'cursor': first['next_cursor']})['error_code'], 'cursor_stale')
        self.assertEqual(operations.operate({**body, 'cursor': 'invalid!'})['error_code'], 'invalid_cursor')

    def test_discovery_does_not_read_other_scopes_or_private_files(self):
        (self.root / 'backend/outside').symlink_to('/tmp', target_is_directory=True)
        (self.root / 'frontend/binary').write_bytes(b'validator\0')
        result = operations.operate({'operation': 'search', 'path': 'frontend', 'query': 'validator'})
        self.assertTrue(result['matches'])
        self.assertFalse(any(row['path'].endswith('binary') for row in result['matches']))
        for scope in ['../outside', '/tmp', '.git', 'missing', 'frontend/src/alpha.ts']:
            with self.assertRaises(ValueError):
                operations.operate({'operation': 'list', 'path': scope})
        for glob in ['../*', '[abc]', '{a,b}', '/tmp/*']:
            with self.assertRaises(ValueError):
                operations.operate({'operation': 'list', 'glob': glob})

    def test_automatic_rules_are_scoped_and_guard_all_mutations(self):
        body = {'path': 'frontend/src/new/deep/file.ts', 'content': 'created'}
        first = self.guarded('create', **body)
        self.assertEqual(first['error_code'], 'instructions_changed')
        self.assertIs(first['executed'], False)
        instructions = first['repository_instructions']
        self.assertEqual([row['path'] for row in instructions['files']], ['AGENTS.md', 'frontend/AGENTS.md', 'frontend/src/AGENTS.md'])
        self.assertNotIn('Backend rules', json.dumps(first))
        self.assertFalse((self.root / body['path']).exists())
        self.assertEqual(self.guarded('create', **body, instruction_digest=instructions['digest'])['status'], 'create')
        (self.root / 'frontend/AGENTS.md').write_text('Changed rules')
        self.assertEqual(self.guarded('delete', path=body['path'], expected_sha256='irrelevant', instruction_digest=instructions['digest'])['error_code'], 'instructions_changed')
        blocked = self.guarded('command_in_directory', cwd='frontend', command='touch should-not-run')
        self.assertEqual(blocked['error_code'], 'instructions_changed')
        self.assertFalse((self.root / 'frontend/should-not-run').exists())
        ready = self.guarded('instructions', path='frontend')['repository_instructions']
        executed = self.guarded('command_in_directory', cwd='frontend', command='touch did-run', instruction_digest=ready['digest'])
        self.assertEqual(executed['exit_code'], 0)
        self.assertTrue((self.root / 'frontend/did-run').is_file())

    def test_guarded_file_scopes_are_not_reported_as_incomplete_instructions(self):
        for action in ['search', 'list', 'instructions']:
            result = self.guarded(action, path='frontend/src/alpha.ts', query='validator')
            self.assertEqual(result['error_code'], 'invalid_scope')
            self.assertIs(result['executed'], False)
            self.assertNotIn('repository_instructions', result)
            self.assertEqual(result['suggested_arguments'], {'path': 'frontend/src', 'glob': 'alpha.ts'})
        result = self.guarded('search', path='frontend/src', glob='alpha.ts', query='validator')
        self.assertEqual(len(result['matches']), 2)
        self.assertTrue(result['repository_instructions']['complete'])

    def test_ignored_linked_binary_oversized_and_aggregate_instructions_block_mutations(self):
        for content in [b'\xff', b'binary\0rules', b'x' * 16001]:
            (self.root / 'AGENTS.md').write_bytes(content)
            result = self.guarded('create', path='blocked.ts')
            self.assertEqual(result['error_code'], 'instructions_incomplete')
            self.assertFalse((self.root / 'blocked.ts').exists())
        for name in ['AGENTS.md', 'frontend/AGENTS.md', 'frontend/src/AGENTS.md']:
            (self.root / name).write_bytes(b'x' * 15000)
        self.assertEqual(self.guarded('create', path='frontend/src/blocked.ts')['error_code'], 'instructions_incomplete')
        (self.root / 'AGENTS.md').unlink()
        (self.root / 'AGENTS.md').symlink_to(self.root / 'frontend/AGENTS.md')
        self.assertEqual(self.guarded('create', path='blocked.ts')['error_code'], 'instructions_incomplete')
        ignored = self.guarded('instructions', path='ignored')['repository_instructions']
        self.assertFalse(ignored['complete'])
        self.assertNotIn('Do not expose', json.dumps(ignored))

    def test_deleted_rules_and_invalid_versioned_protocol(self):
        rules = self.guarded('instructions')['repository_instructions']
        (self.root / 'AGENTS.md').unlink()
        removed = self.guarded('create', path='new.ts', instruction_digest=rules['digest'])
        self.assertEqual(removed['error_code'], 'instructions_changed')
        self.assertEqual(removed['repository_instructions']['files'], [])
        self.assertEqual(self.guarded('create', path='new.ts', instruction_digest=removed['repository_instructions']['digest'])['status'], 'create')
        with self.assertRaises(ValueError):
            operations.operate({'operation': 'repository_v1', 'path': 'bad.ts'})
