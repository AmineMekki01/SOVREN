"""app.py reads its required config at import time (fail-closed, so a missing
SANDBOX_TOKEN can never yield an open /execute). These have to be in the
environment before the first `import app` anywhere in the suite."""
import os

os.environ.setdefault("HOST_WORKDIR_ROOT", "/tmp/sandbox-workdirs")
os.environ["SANDBOX_TOKEN"] = "test-token"
