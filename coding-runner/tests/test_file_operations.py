"""Execute the production harness against temporary files, without a model."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'harness'))
spec = importlib.util.spec_from_file_location('operations', Path(__file__).parents[1] / 'harness' / 'operations.py')
operations = importlib.util.module_from_spec(spec)
spec.loader.exec_module(operations)


class FileOperationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        replacement = patch.object(operations, 'ROOT', self.root)
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_create_needs_no_read_and_refuses_even_empty_existing_files(self):
        body = {'operation': 'create', 'path': 'src/validator.spec.ts', 'content': ''}
        absent = operations.operate({'operation': 'read', 'path': body['path']})
        self.assertEqual(absent['error_code'], 'file_not_found')
        self.assertEqual(absent['next_operation'], 'create')
        created = operations.operate(body)
        self.assertEqual(created['status'], 'create')
        self.assertEqual(operations.operate({'operation': 'read', 'path': body['path']})['sha256'], created['sha256'])
        refused = operations.operate({**body, 'content': 'overwrite'})
        self.assertEqual(refused['error_code'], 'file_exists')
        self.assertEqual((self.root / body['path']).read_text(), '')

    def test_file_created_during_operation_is_preserved_and_temporary_file_removed(self):
        link = os.link
        def collision(source, target):
            target.write_text('intervening user work')
            return link(source, target)
        with patch.object(operations.os, 'link', side_effect=collision):
            result = operations.operate({'operation': 'create', 'path': 'raced.txt', 'content': 'agent content'})
        self.assertEqual(result['error_code'], 'file_exists')
        self.assertEqual((self.root / 'raced.txt').read_text(), 'intervening user work')
        self.assertEqual(list(self.root.glob('.sovren-*')), [])

    def test_missing_edit_has_no_side_effect_and_legacy_creation_is_supported(self):
        for operation in ['write', 'delete']:
            result = operations.operate({'operation': operation, 'path': 'missing/deep/file.ts', 'content': 'text'})
            self.assertEqual(result['error_code'], 'file_not_found')
            self.assertFalse((self.root / 'missing').exists())
        result = operations.operate({'operation': 'write', 'path': 'legacy.txt', 'expected_sha256': 'new', 'content': 'compatible'})
        self.assertEqual(result['status'], 'write')
        self.assertEqual((self.root / 'legacy.txt').read_text(), 'compatible')

    def test_existing_file_still_requires_current_hash_and_paths_stay_confined(self):
        target = self.root / 'existing.txt'
        target.write_text('user work')
        with self.assertRaisesRegex(ValueError, 'SHA256'):
            operations.operate({'operation': 'write', 'path': target.name, 'content': 'overwrite'})
        self.assertEqual(target.read_text(), 'user work')
        for name in ['../outside', '/tmp/outside', '.git/config']:
            with self.assertRaises(ValueError):
                operations.operate({'operation': 'create', 'path': name, 'content': 'text'})
        with self.assertRaisesRegex(ValueError, '256 KB'):
            operations.operate({'operation': 'create', 'path': 'oversize/file', 'content': 'x' * 256001})
        self.assertFalse((self.root / 'oversize').exists())

    def test_exact_patch_preserves_surrounding_bytes_line_endings_and_mode(self):
        source = b'\xef\xbb\xbfheading\r\n' + b'unchanged line\r\n' * 30000 + b'target = "old";\r\nlast line'
        target = self.root / 'large.txt'
        target.write_bytes(source)
        target.chmod(0o755)
        read = operations.operate({'operation': 'read', 'path': target.name})
        result = operations.operate({'operation': 'patch', 'path': target.name, 'expected_sha256': read['sha256'],
                                     'old_text': 'target = "old";', 'new_text': 'target = "new 😀";'})
        self.assertEqual(result['status'], 'patch')
        self.assertEqual(target.read_bytes(), source.replace(b'target = "old";', 'target = "new 😀";'.encode()))
        self.assertEqual(target.stat().st_mode & 0o777, 0o755)
        self.assertEqual(operations.operate({'operation': 'read', 'path': target.name})['sha256'], result['sha256'])

    def test_bad_patch_matches_and_stale_hash_do_not_modify_the_file(self):
        target = self.root / 'matches.txt'
        target.write_text('aaa\nunchanged')
        read = operations.operate({'operation': 'read', 'path': target.name})
        for old, new, code in [('absent', 'fixed', 'patch_not_found'), ('aa', 'fixed', 'patch_ambiguous'),
                               ('', 'fixed', 'invalid_patch'), ('aaa', 'aaa', 'patch_no_change')]:
            result = operations.operate({'operation': 'patch', 'path': target.name, 'expected_sha256': read['sha256'], 'old_text': old, 'new_text': new})
            self.assertEqual(result['error_code'], code)
            self.assertEqual(target.read_text(), 'aaa\nunchanged')
        target.write_text('user edited')
        with self.assertRaisesRegex(ValueError, 'SHA256'):
            operations.operate({'operation': 'patch', 'path': target.name, 'expected_sha256': read['sha256'], 'old_text': 'aaa', 'new_text': 'fixed'})
        self.assertEqual(target.read_text(), 'user edited')

    def test_patch_detects_an_intervening_edit_and_cleans_temporary_content(self):
        target = self.root / 'existing.txt'
        target.write_text('original')
        read = operations.operate({'operation': 'read', 'path': target.name})
        mkstemp = tempfile.mkstemp
        def intervening_edit(*args, **kwargs):
            descriptor, temporary = mkstemp(*args, **kwargs)
            target.write_text('intervening user work')
            return descriptor, temporary
        with patch.object(operations.tempfile, 'mkstemp', side_effect=intervening_edit):
            result = operations.operate({'operation': 'patch', 'path': target.name, 'expected_sha256': read['sha256'], 'old_text': 'original', 'new_text': 'fixed'})
        self.assertEqual(result['error_code'], 'file_changed')
        self.assertEqual(target.read_text(), 'intervening user work')
        self.assertEqual(list(self.root.glob('.sovren-*')), [])

    def test_patch_bounds_snippets_and_rejects_binary_content(self):
        target = self.root / 'binary.txt'
        target.write_bytes(b'a\0b')
        read = operations.operate({'operation': 'read', 'path': target.name})
        result = operations.operate({'operation': 'patch', 'path': target.name, 'expected_sha256': read['sha256'], 'old_text': 'a', 'new_text': 'x' * 64001})
        self.assertEqual(result['error_code'], 'invalid_patch')
        with self.assertRaisesRegex(ValueError, 'NUL'):
            operations.operate({'operation': 'patch', 'path': target.name, 'expected_sha256': read['sha256'], 'old_text': 'a', 'new_text': 'b'})
        self.assertEqual(target.read_bytes(), b'a\0b')

    def test_tooling_metadata_matches_the_shared_native_fixture_without_script_execution(self):
        project = json.loads((Path(__file__).parent / 'fixtures/tooling-project.json').read_text())
        for name, content in project.items():
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        (self.root / 'frontend/.npmrc').write_text('//registry.example/:_authToken=private')
        result = operations.operate({'operation': 'tooling', 'cwd': 'frontend'})
        inventory = {item['path']: item for item in result['files']}
        self.assertEqual(result['cwd'], 'frontend')
        self.assertEqual(result['issues'], [])
        self.assertEqual(inventory['frontend/package.json']['content'], project['frontend/package.json'])
        self.assertEqual(len(inventory['frontend/package.json']['sha256']), 64)
        self.assertEqual(inventory['package.json']['content'], project['package.json'])
        self.assertEqual(inventory['pyproject.toml']['content'], project['pyproject.toml'])
        self.assertNotIn('content', inventory['frontend/package-lock.json'])
        self.assertNotIn('frontend/.npmrc', inventory)
        self.assertFalse((self.root / 'frontend/should-not-exist').exists())

    def test_tooling_refuses_unsafe_directories_and_bounds_unavailable_metadata(self):
        (self.root / 'frontend').mkdir()
        for cwd in ['../outside', '/tmp', '.git', 'missing']:
            with self.assertRaises(ValueError):
                operations.operate({'operation': 'tooling', 'cwd': cwd})
        (self.root / 'package.json').write_text('{}')
        (self.root / 'frontend/package.json').symlink_to(self.root / 'package.json')
        result = operations.operate({'operation': 'tooling', 'cwd': 'frontend'})
        self.assertIn({'path': 'frontend/package.json', 'code': 'metadata_unavailable'}, result['issues'])
        (self.root / 'frontend/package.json').unlink()
        (self.root / 'frontend/package.json').write_text('x' * 64001)
        result = operations.operate({'operation': 'tooling', 'cwd': 'frontend'})
        self.assertTrue(result['truncated'])
        self.assertIn({'path': 'frontend/package.json', 'code': 'metadata_limit'}, result['issues'])


if __name__ == '__main__':
    unittest.main()
