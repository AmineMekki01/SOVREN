"""Owned, bounded jobs; request timeouts never cause a command to run twice."""
import asyncio
import time
import threading
import uuid


class ManagedJobs:
    def __init__(self, execute, slots, max_seconds=14400):
        self.execute, self.slots, self.max_seconds = execute, slots, max_seconds
        self.jobs = {}

    @staticmethod
    def view(job):
        return {key: value for key, value in job.copy().items() if key not in {'cancel', 'task', 'workspace'}}

    def stop(self, job):
        job['cancel'].set()
        if job['state'] == 'queued':
            job.update(state='cancelled', exit_code=130, error='Job cancelled before execution.')
            job['task'].cancel()

    async def start(self, workspace, body, instructions):
        finished = [key for key, job in self.jobs.items() if job['state'] not in {'running', 'queued'}]
        for key in finished[:-20]:
            self.jobs.pop(key, None)
        seconds = body.get('timeout_seconds', 1800)
        if not 1 <= seconds <= self.max_seconds:
            return {'error': f'Job timeout must be between 1 and {self.max_seconds} seconds.', 'executed': False}
        active = [j for j in self.jobs.values() if j['state'] in {'queued', 'running'}]
        if any(j['workspace'] == workspace for j in active) or len(active) >= 8:
            return {'error': 'A managed command is already active or the job queue is full. Poll or cancel existing jobs.', 'executed': False}
        job_id = str(uuid.uuid4())
        job = dict(job_id=job_id, job_kind='command', workspace=workspace, command=body['command'],
                   cwd=body.get('cwd', '.'), state='queued', stdout='', output_truncated=False,
                   started_at=time.time(), cancel=threading.Event(), repository_instructions=instructions)
        self.jobs[job_id] = job

        async def run():
            try:
                async with self.slots:
                    if job['cancel'].is_set():
                        job.update(state='cancelled', exit_code=130, error='Job cancelled before execution.')
                        return
                    job['state'] = 'running'
                    result = await asyncio.to_thread(self.execute, workspace, body, job)
                    # Command output is not authority over owner IDs, process
                    # handles or cancellation. Retain only result evidence.
                    job.update({key: value for key, value in result.items() if key in {
                        'stdout', 'output_truncated', 'exit_code', 'revision_before', 'revision_after',
                        'revision_error', 'error', 'error_code', 'repository_instructions',
                    }})
                    job['state'] = 'cancelled' if job['cancel'].is_set() else 'completed' if result.get('exit_code') == 0 and not result.get('error') else 'failed'
                    if job['cancel'].is_set():
                        job.update(exit_code=130, error='Managed job cancelled. Changes may be partial.')
            except Exception:
                job.update(state='failed', error='Managed job failed. Inspect the workspace before retrying.')
            finally:
                finished = [key for key, j in self.jobs.items() if j['state'] not in {'running', 'queued'}]
                for key in finished[:-20]:
                    self.jobs.pop(key, None)
        job['task'] = asyncio.create_task(run())
        return self.view(job)

    async def status(self, workspace, job_id, wait=0, cancel=False):
        job = self.jobs.get(job_id)
        if not job or job['workspace'] != workspace:
            return {'job_id': job_id, 'state': 'unknown', 'error': 'Job unavailable for this workspace. Do not assume completion after a runner restart.'}
        if cancel:
            self.stop(job)
        if not job['task'].done() and (wait or cancel):
            await asyncio.wait([job['task']], timeout=20 if cancel else min(20, max(0, wait)))
        return self.view(job)

    def active(self, workspace):
        return [j for j in self.jobs.values() if j['workspace'] == workspace and j['state'] in {'queued', 'running'}]

    async def close(self, workspace=None):
        rows = [j for j in self.jobs.values() if (not workspace or j['workspace'] == workspace) and j['state'] in {'queued', 'running'}]
        for job in rows:
            self.stop(job)
        if rows:
            await asyncio.wait([j['task'] for j in rows], timeout=25)
