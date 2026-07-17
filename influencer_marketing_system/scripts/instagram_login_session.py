"""Initialize a dedicated Instagram browser login session."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.layer1_collection.sources.instagram_source import InstagramDataSource, default_instagram_user_data_dir


def _emit_result(result: dict, as_json: bool = False, output: str = "") -> None:
    if as_json:
        text = json.dumps(result, ensure_ascii=False, indent=2)
        print(text)
    else:
        print(result.get("status", "unknown"))
        print(result.get("message", ""))
        if result.get("url"):
            print(result["url"])
    if output:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Open a dedicated browser profile for Instagram login")
    parser.add_argument(
        "--user-data-dir",
        default=str(default_instagram_user_data_dir()),
        help="Dedicated Playwright browser profile directory",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Only check whether the login profile exists",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Open Instagram with the saved profile and verify whether it looks logged in",
    )
    parser.add_argument(
        "--wait-seconds",
        type=int,
        default=180,
        help="Seconds to wait for manual login when opening the browser",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON for --check or --verify",
    )
    parser.add_argument(
        "--output",
        default="",
        help="Optional path to write the JSON status result",
    )
    args = parser.parse_args(argv)

    source = InstagramDataSource(user_data_dir=Path(args.user_data_dir))
    if args.check:
        health = source.health_check()
        _emit_result(health, as_json=args.json, output=args.output)
        return 0 if health["status"] == "ready" else 1
    if args.verify:
        result = source.verify_login_interactive_state()
        _emit_result(result, as_json=args.json, output=args.output)
        return 0 if result["status"] == "maybe_ready" else 1

    source.login_interactive(wait_seconds=args.wait_seconds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
