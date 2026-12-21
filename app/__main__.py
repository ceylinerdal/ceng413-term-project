"""Entry point: `python -m app`.

Starting uvicorn from Python (instead of a shell command) keeps this process
as PID 1 in the container, so it receives SIGTERM directly. On SIGTERM uvicorn
stops accepting new connections, lets in-flight requests finish for up to
SHUTDOWN_GRACE_SECONDS, then exits.
"""

import uvicorn

from app import config

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        # All interfaces on purpose: inside a container the platform reaches the
        # app through the pod's network address, not through 127.0.0.1.
        host="0.0.0.0",  # nosec B104
        port=config.PORT,
        timeout_graceful_shutdown=config.SHUTDOWN_GRACE_SECONDS,
    )
