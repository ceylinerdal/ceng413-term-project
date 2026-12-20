"""All configuration comes from environment variables (12-factor).

Nothing here is a secret default: DATABASE_URL is injected by the platform
when the Postgres component is linked to the service.
"""

import os

# Port the HTTP server listens on. Must match EXPOSE in the Dockerfile and the
# service port configured in VibeHub (8080).
PORT = int(os.getenv("PORT", "8080"))

# Postgres connection string. Empty until the Postgres component is linked.
DATABASE_URL = os.getenv("DATABASE_URL", "")

# How long uvicorn waits for in-flight requests after SIGTERM before exiting.
SHUTDOWN_GRACE_SECONDS = int(os.getenv("SHUTDOWN_GRACE_SECONDS", "20"))
