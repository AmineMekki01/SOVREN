"""Run the production job manager with a fake executor, without Docker or a model."""
import asyncio
import importlib.util
from pathlib import Path
import time
import unittest

spec = importlib.util.spec_from_file_location('managed_runner_jobs', Path(__file__).parents[1] / 'jobs.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class JobTests(unittest.IsolatedAsyncioTestCase):
    async def test_running_job_returns_immediately_then_has_real_terminal_evidence(self):
        def execute(workspace, body, job):
            job['stdout'] = 'building'
            time.sleep(.1)
            return {'exit_code': 0, 'stdout': 'built', 'revision_before': 'source', 'revision_after': 'source',
                    'workspace': 'intruder', 'job_id': 'forged', 'task': 'not a task', 'cancel': 'not a handle'}
        manager = module.ManagedJobs(execute, asyncio.Semaphore(1), 600)
        body = {'command': 'npm run build', 'cwd': 'ui', 'timeout_seconds': 600}
        started = await manager.start('owned', body, {'complete': True})
        self.assertEqual(started['state'], 'queued')
        self.assertNotIn('exit_code', started)
        duplicate = await manager.start('owned', body, {})
        self.assertFalse(duplicate['executed'])
        foreign = await manager.status('other', started['job_id'])
        self.assertEqual(foreign['state'], 'unknown')
        self.assertNotIn('command', foreign)
        final = await manager.status('owned', started['job_id'], wait=2)
        self.assertEqual(final['state'], 'completed')
        self.assertEqual(final['job_id'], started['job_id'])
        self.assertEqual(final['exit_code'], 0)
        self.assertEqual(final['stdout'], 'built')
        self.assertEqual(final['revision_before'], final['revision_after'])

    async def test_cancel_is_scoped_and_failure_cannot_pass_verification(self):
        def execute(workspace, body, job):
            job['cancel'].wait(2)
            return {'exit_code': 0, 'stdout': 'partial changes'}
        manager = module.ManagedJobs(execute, asyncio.Semaphore(1))
        started = await manager.start('owned', {'command': 'slow test'}, {})
        await asyncio.sleep(.02)
        denied = await manager.status('other', started['job_id'], cancel=True)
        self.assertEqual(denied['state'], 'unknown')
        final = await manager.status('owned', started['job_id'], cancel=True)
        self.assertEqual(final['state'], 'cancelled')
        self.assertEqual(final['exit_code'], 130)
        self.assertIn('partial', final['error'])

    async def test_configured_limits_and_shutdown(self):
        def execute(workspace, body, job):
            job['cancel'].wait(2)
            return {'exit_code': 1}
        manager = module.ManagedJobs(execute, asyncio.Semaphore(1), 600)
        refused = await manager.start('owned', {'command': 'slow', 'timeout_seconds': 601}, {})
        self.assertFalse(refused['executed'])
        self.assertEqual(manager.jobs, {})
        started = await manager.start('owned', {'command': 'slow', 'timeout_seconds': 600}, {})
        await manager.close()
        self.assertEqual((await manager.status('owned', started['job_id']))['state'], 'cancelled')

    async def test_queued_job_can_be_cancelled_without_waiting_for_a_slot(self):
        def execute(*args):
            self.fail('Cancelled queued command must never execute.')
        manager = module.ManagedJobs(execute, asyncio.Semaphore(0))
        started = await manager.start('owned', {'command': 'do not start'}, {})
        final = await manager.status('owned', started['job_id'], cancel=True)
        self.assertEqual(final['state'], 'cancelled')
        self.assertEqual(final['exit_code'], 130)
        self.assertEqual(manager.active('owned'), [])


if __name__ == '__main__':
    unittest.main()
