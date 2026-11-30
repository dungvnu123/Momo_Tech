"""Read usage JSONL from a file or stdin; never contact a model or database."""

import argparse
import json
import sys
from pathlib import Path

from .usage import TRACE_FIELDS, summarize_usage


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--logs", default="-", help="Usage log path, '-' or 'stdin' (default: stdin)")
    parser.add_argument("--group-by", choices=("auto", *TRACE_FIELDS), default="auto",
                        help="Auto: run, event, conversation, request, then alert; choose a field to combine its records")
    args = parser.parse_args(argv)
    try:
        if args.logs in {"-", "stdin"}:
            result = summarize_usage(sys.stdin, group_by=args.group_by)
        else:
            with Path(args.logs).open(encoding="utf-8-sig", errors="replace") as source:
                result = summarize_usage(source, group_by=args.group_by)
    except OSError:
        parser.error("Cannot read the usage log")
    print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
