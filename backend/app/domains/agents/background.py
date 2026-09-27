"""Fire-and-forget task helper shared by the graph, its nodes, and the
workflow engine. Lives on its own so a node module can use it without
importing graph.py, which imports the nodes back."""
import asyncio

_BACKGROUND_TASKS: set[asyncio.Task] = set()


def spawn_background(coro) -> asyncio.Task:
    """Run a coroutine detached, keeping a strong reference until it finishes
    so the loop cannot garbage-collect a pending task mid-flight."""
    task = asyncio.create_task(coro)
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return task
