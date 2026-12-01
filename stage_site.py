"""Export the playable Relay Heat assets for a static website."""

import argparse
from pathlib import Path
from shutil import copyfile

from kiosk import ASSETS, ROOT


def stage_site(destination):
    destination = destination.resolve()
    if destination == ROOT:
        raise ValueError("Choose a separate export folder")

    destination.mkdir(parents=True, exist_ok=True)
    for source in sorted({filename for filename, _ in ASSETS.values()}):
        copyfile(ROOT / source, destination / source)
    (destination / ".nojekyll").write_text("", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    stage_site(parser.parse_args().destination)


if __name__ == "__main__":
    main()
