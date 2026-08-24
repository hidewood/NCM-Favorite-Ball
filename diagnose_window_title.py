from __future__ import annotations

from app.window_title_reader import (
    read_current_track_from_title,
    window_titles,
)


def main() -> int:
    print("=== CloudMusic window titles ===")
    for title in window_titles():
        print(repr(title))

    print()
    print("=== Parsed current song ===")
    try:
        print(read_current_track_from_title())
    except Exception as exc:
        print(type(exc).__name__ + ":", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
