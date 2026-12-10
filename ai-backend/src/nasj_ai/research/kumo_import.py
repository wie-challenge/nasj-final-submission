"""Command-line interface for private Kumo research imports."""

import argparse
import errno
import json
import subprocess
import sys
from pathlib import Path

from .archive import Rejected
from .kumo_package import ARCHIVE, FROZEN, validate
from .kumo_store import DEFAULT_STORAGE, import_package, storage_path, verified_result

EXIT_CODES = {
    "INTEGRITY_FAILURE": 3,
    "SECURITY_REJECTION": 4,
    "INSUFFICIENT_STORAGE": 5,
    "STORAGE_FAILURE": 6,
    "NOT_IMPORTED": 7,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("validate", "import", "verify", "status"))
    parser.add_argument("--source", type=Path)
    parser.add_argument("--storage", type=Path, default=DEFAULT_STORAGE)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true", help="Emit compact JSON")
    args = parser.parse_args(argv)
    if args.operation in {"validate", "import"} and args.source is None:
        parser.error("--source is required for validate and import")
    if args.dry_run and args.operation not in {"validate", "import"}:
        parser.error("--dry-run is available for validate and import")
    try:
        if args.operation == "validate" or args.dry_run:
            report, _ = validate(args.source)
            result = {"status": "VALIDATED", "verification": report}
        elif args.operation == "import":
            result = import_package(args.source, args.storage)
        else:
            package = storage_path(args.storage) / FROZEN.hashes[ARCHIVE]
            if not package.exists() and not package.is_symlink():
                raise Rejected("Package is absent", "NOT_IMPORTED")
            result = verified_result(package, FROZEN, "VERIFIED")
    except (Rejected, OSError, subprocess.SubprocessError) as exc:
        if isinstance(exc, Rejected):
            code, message = exc.code, str(exc)
        elif isinstance(exc, OSError) and exc.errno == errno.ELOOP:
            code, message = "SECURITY_REJECTION", "Symlink rejected"
        elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            code, message = "INSUFFICIENT_STORAGE", "Filesystem ran out of space"
        else:
            code, message = "STORAGE_FAILURE", "Source, storage or repository metadata unavailable"
        print(json.dumps({"status": code, "error": message}), file=sys.stderr)
        return EXIT_CODES[code]
    print(json.dumps(result, sort_keys=True, indent=None if args.json else 2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
