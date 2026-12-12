"""Compatibility entrypoint for the Rahat Security Engine.

The former interactive agent was retired from the default execution path.
Use the explicit, read-only RSE CLI instead:
    python -m rse.cli /path/to/approved/repository --json
"""

from rse.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
