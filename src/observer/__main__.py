"""CLI entrypoint for running Observer as a long-running service."""

from __future__ import annotations

import sys

from observer.config import ObserverConfig
from observer.runtime import build_runtime


def main() -> int:
    """Load configuration from environment/`.env` and run Observer until shutdown."""
    config = ObserverConfig.from_env(env_file=".env")
    runtime = build_runtime(config)
    runtime.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
