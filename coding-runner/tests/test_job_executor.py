"""Actual API/container configuration with Docker stubs; no Docker or browser launch."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
import uuid

sys.path.insert(0, str(Path(__file__).parents[1]))
docker = types.ModuleType('docker')
docker.from_env = Mock()
docker.types = types.SimpleNamespace(LogConfig=lambda **kwargs: kwargs)
docker.errors = types.SimpleNamespace(APIError=RuntimeError)
spec = importlib.util.spec_from_file_location('job_executor', Path(__file__).parents[1] / 'app.py')
executor = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'docker': docker}), patch.dict(os.environ, {'CODING_TOKEN': 'unit-only-synthetic-token'}):
    spec.loader.exec_module(executor)


class ExecutorTests(unittest.IsolatedAsyncioTestCase):
    async def test_long_job_container_keeps_resource_isolation_and_independent_deadline(self):
        workspace = str(uuid.uuid4())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / workspace / 'tree').mkdir(parents=True)
            client, container = Mock(), Mock()
            client.containers.list.return_value = []
            client.containers.run.return_value = container
            container.wait.return_value = {'StatusCode': 0}
            container.logs.return_value = b'actual output\nSOVREN_RESULT=' + json.dumps({'exit_code': 0, 'revision_before': 'current', 'revision_after': 'current'}).encode()
            with patch.object(executor, 'ROOT', root), patch.object(docker, 'from_env', return_value=client):
                result = await asyncio.to_thread(executor.execute, workspace, {'operation': 'command', 'command': 'test', 'timeout_seconds': 900})
            options = client.containers.run.call_args.kwargs
            self.assertEqual(options['network_mode'], 'none')
            self.assertTrue(options['read_only'])
            self.assertEqual(options['pids_limit'], 128)
            self.assertEqual(options['mem_limit'], '1g')
            self.assertEqual(options['entrypoint'][:4], ['timeout', '--signal=TERM', '--kill-after=2', '900s'])
            self.assertEqual(options['labels']['sovren.coding.workspace'], workspace)
            self.assertFalse(any('docker.sock' in value for value in options['volumes']))
            self.assertEqual(result['stdout'], 'actual output')
            self.assertEqual(result['exit_code'], 0)
            container.remove.assert_called_once_with(force=True)
            client.close.assert_called_once()

    async def test_commands_cannot_be_restarted_while_an_old_container_still_runs(self):
        workspace = str(uuid.uuid4())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / workspace / 'tree').mkdir(parents=True)
            client = Mock()
            client.containers.list.return_value = [Mock()]
            with patch.object(executor, 'ROOT', root), patch.object(docker, 'from_env', return_value=client):
                with self.assertRaises(executor.HTTPException) as raised:
                    executor.execute(workspace, {'operation': 'command', 'command': 'do not replay'})
            self.assertEqual(raised.exception.status_code, 409)
            client.containers.run.assert_not_called()

    async def test_api_preserves_guarded_command_scope_and_returns_before_job_completion(self):
        workspace = str(uuid.uuid4())
        envelope = {'complete': True, 'digest': 'ack', 'files': ['AGENTS.md']}
        calls = []
        def execute(workspace, body, job=None):
            calls.append(body)
            if job is None:
                return {'repository_instructions': envelope}
            job['cancel'].wait(.05)
            return {'exit_code': 0, 'revision_before': 'current', 'revision_after': 'current', 'repository_instructions': envelope}
        manager = executor.ManagedJobs(execute, asyncio.Semaphore(1))
        with patch.object(executor, 'execute', execute), patch.object(executor, 'jobs', manager):
            body = executor.Operation(operation='repository_v1', action='command_start', command='npm test', cwd='ui', timeout_seconds=900, instruction_digest='ack')
            result = await executor.operation(workspace, body)
            self.assertEqual(result['state'], 'queued')
            self.assertNotIn('exit_code', result)
            final = await executor.operation(workspace, executor.Operation(operation='command_status', job_id=result['job_id'], wait_seconds=2))
            self.assertEqual(final['state'], 'completed')
            self.assertEqual(calls[-1]['operation'], 'repository_v1')
            self.assertEqual(calls[-1]['action'], 'command_in_directory')
            self.assertEqual(calls[-1]['cwd'], 'ui')
            self.assertEqual(calls[-1]['instruction_digest'], 'ack')
            refused = await executor.operation(workspace, body.model_copy(update={'instruction_digest': 'old'}))
            self.assertEqual(refused['error_code'], 'instructions_changed')
            self.assertFalse(refused['executed'])


if __name__ == '__main__':
    unittest.main()
