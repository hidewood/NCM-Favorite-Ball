from __future__ import annotations

from pprint import pprint

from app.config import Config
from app.cloudmusic_control import (
    diagnostic_state,
    _read_store_state,
)


def main() -> int:
    config = Config()

    print("=== CDP transport ===")
    pprint(diagnostic_state(config))
    print()

    print("=== CloudMusic player store ===")
    try:
        pprint(_read_store_state(config.cdp_port))
    except Exception as exc:
        print(type(exc).__name__ + ":", exc)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
