"""Estimate space for simultaneously live checkpoint images without writing to the volume."""
import argparse
import json
from pathlib import Path
import shutil

from page_count import blocks
from image_space import reserve
from free_space import remaining


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volume", type=Path, help="existing directory on the intended volume")
    parser.add_argument("--image-bytes", type=int, default=256 * 1024**2 + 4096,
                        help="on-disk image size including header and checksum")
    parser.add_argument("--copies", type=int, default=3, help="simultaneous images, including transfer and replacement")
    args = parser.parse_args(argv)
    if not args.volume.is_dir() or args.image_bytes <= 0 or args.copies <= 0:
        parser.error("choose a directory, positive image size and positive copy count")
    block = 1024**2
    budget = shutil.disk_usage(args.volume).free // block
    size = dict(payload=args.image_bytes, block=block)
    required = reserve(**size, copies=args.copies)
    left = remaining(**size, copies=args.copies, budget=budget)
    print(json.dumps(dict(image_mib=blocks(**size), reserve_mib=required, free_mib=budget,
                          remaining_mib=left, fits=left >= 0)))
    return 0 if left >= 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
