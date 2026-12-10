"""CLI.

  python -m briefing run              # 정기/재시도 패스 (최종 상태 소스는 건너뜀)
  python -m briefing run --force      # 수동 새로고침: 전 소스 강제 재수집
  python -m briefing run --only hd    # 특정 소스만 (hd, hhiun, economy, editorial)
  python -m briefing status           # 오늘 상태 출력
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from . import notify, pipeline
from .timeutil import now_kst


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="briefing")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--force", action="store_true", help="COMPLETED/MISSED 소스도 재수집")
    r.add_argument("--only", default="", help="쉼표로 구분한 소스 키")
    r.add_argument("--no-notify", action="store_true")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.cmd == "status":
        doc = pipeline.load_doc(now_kst().date())
        for st in doc["sources"].values():
            print(f"{st['label']:<10} {st['status']:<9} {len(st['items']):>3}건  {st['message']}")
        return 0

    only = [s.strip() for s in args.only.split(",") if s.strip()] or None
    if only:
        unknown = set(only) - set(pipeline.SOURCES)
        if unknown:
            ap.error(f"알 수 없는 소스: {', '.join(unknown)} (가능: {', '.join(pipeline.SOURCES)})")
    if not args.force and not only and not pipeline.needs_run():
        print("오늘 모든 소스가 이미 최종 상태입니다. (--force 로 강제 재수집)")
        return 0
    doc = pipeline.run(force=args.force or bool(only), only=only)
    summary = {k: {"status": v["status"], "items": len(v["items"]), "next_retry": v["next_retry"]}
               for k, v in doc["sources"].items()}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    msg = notify.report(doc)
    if msg and not args.no_notify:
        notify.telegram(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
