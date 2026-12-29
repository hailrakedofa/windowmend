"""Build a deterministic, dependency-free Python zipapp using only the standard library."""
from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "windowmend"


def build(target):
    target.parent.mkdir(parents=True, exist_ok=True)
    items = {"__main__.py": b"from windowmend.cli import main\nraise SystemExit(main())\n",
             "LICENSE": (ROOT / "LICENSE").read_bytes()}
    for source in PACKAGE.rglob("*"):
        if source.is_file() and (source.suffix in {".py", ".json"} or source.name == "py.typed"):
            items["windowmend/" + source.relative_to(PACKAGE).as_posix()] = source.read_bytes()
    with ZipFile(target, "w") as archive:
        for name in sorted(items):
            info = ZipInfo(name, (2024, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, items[name])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
