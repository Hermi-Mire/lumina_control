"""Allow running via `python -m lumina_control`."""

from .app import main

if __name__ == "__main__":
    raise SystemExit(main())
