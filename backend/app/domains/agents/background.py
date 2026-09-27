"""Fire-and-forget task helper shared by the graph, its nodes, and the
workflow engine. Lives on its own so a node module can use it without
importing graph.py, which imports the nodes back."""
import asyncio
import logging

logger = logging.getLogger(__name__)

_BACKGROUND_TASKS: set[asyncio.Task] = set()


def spawn_background(coro) -> asyncio.Task:
    """Run a coroutine detached, keeping a strong reference until it finishes
    so the loop cannot garbage-collect a pending task mid-flight."""
    task = asyncio.create_task(coro)
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return task


async def drain_background(timeout: float = 10.0) -> int:
    """Wait for in-flight background tasks during graceful shutdown.

    Returns how many were still running when the timeout hit. Callers should
    log the remainder - those tasks die with the loop.
    """
    tasks = [t for t in _BACKGROUND_TASKS if not t.done()]
    if not tasks:
        return 0
    _, pending = await asyncio.wait(tasks, timeout=timeout)
    return len(pending)
