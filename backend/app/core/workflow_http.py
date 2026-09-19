"""Guardrails for outbound HTTP steps in customer workflows.

The default is deliberately conservative. Platform staff can approve a
tenant-specific increase, but no customer workflow can hold a connection open
without an upper bound.
"""

DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS = 120.0
MAX_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS = 600.0
