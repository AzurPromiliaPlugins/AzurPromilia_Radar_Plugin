"""Build matching public source and Windows archives from an explicit source inventory."""

import argparse
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "AzurPromilia_Radar_Plugin"


def source_files():
    paths = (ROOT / "release" / "source-files.txt").read_text(encoding="utf-8").splitlines()
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate release source entry")
    for name in paths:
        path = PurePosixPath(name)
        if not path.parts or path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
            raise ValueError(f"Invalid release source entry {name!r}")
        local_dirs = {"diagnostics", "localartifacts", "hook", "dist", ".git"}
        private_file = path.name.lower() == "azurcapture.dll" or path.name.lower().endswith(
            ("-lua.proto", ".log", ".jsonl", ".capture", ".pyc"))
        if local_dirs.intersection(part.casefold() for part in path.parts) or private_file:
            raise ValueError(f"Local material cannot be packaged: {name}")
        target = (ROOT / name).resolve(strict=True)
        if not target.is_relative_to(ROOT) or target.is_relative_to(ROOT / "Diagnostics") or not target.is_file():
            raise ValueError(f"Release source must be a public file inside the checkout: {name}")
    return paths


def archive(output, directory, names):
    with ZipFile(output, "w") as zipped:
        for name in sorted(names):
            member = ZipInfo(name)
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            zipped.writestr(member, (directory / name).read_bytes(), compress_type=ZIP_DEFLATED)
    with ZipFile(output) as zipped:
        if zipped.testzip() is not None:
            raise ValueError(f"ZIP verification failed: {output.name}")


def build(output):
    if os.name != "nt":
        raise SystemExit("Build the Windows release on Windows x64.")
    import msvcrt

    match = re.search(r'const string Number = "(\d+\.\d+\.\d+)";',
                      (ROOT / "release" / "Version.cs").read_text(encoding="utf-8"))
    if not match:
        raise ValueError("Missing release version")
    version = match[1]
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".stage-", dir=output) as tmp:
        work = Path(tmp)
        source, windows, result = (work / name for name in ("source", "windows", "result"))
        result.mkdir()
        names = source_files()
        for name in names:
            target = source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        stem = f"{PLUGIN}-{version}"
        archive(result / f"{stem}-source.zip", source, names)
        subprocess.run(["powershell.exe", "-NoProfile", "-File", str(source / "build_plugin.ps1"),
                        "-DistributionDirectory", str(windows)], cwd=source, check=True)
        for name in ("LICENSE", "THIRD_PARTY.md"):
            shutil.copyfile(source / name, windows / name)
        guides = {"README.md", "README.zh-CN.md"}
        for name in guides:
            shutil.copyfile(source / "release" / name, windows / name)
        files = {PLUGIN + ".dll", "LICENSE", "THIRD_PARTY.md"} | guides
        if {p.relative_to(windows).as_posix() for p in windows.rglob("*") if p.is_file()} != files:
            raise ValueError("Unexpected binary distribution files")
        archive(result / f"{stem}-win-x64.zip", windows, files)
        sums = "".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(result.glob("*.zip")))
        (result / "SHA256SUMS").write_bytes(sums.encode("ascii"))

        target = output / version
        # Each concurrent build has its own complete staging tree. Serialize only the final swap.
        with (output / ".publish.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                previous = work / "previous"
                if target.exists():
                    if set(p.name for p in target.iterdir()) != {p.name for p in result.iterdir()}:
                        raise ValueError(f"Refusing to replace unrelated files in {target}")
                    target.rename(previous)
                try:
                    result.rename(target)
                except BaseException:
                    if previous.exists():
                        previous.rename(target)
                    raise
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    print(target)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=ROOT / "dist" / "releases")
    build(cli.parse_args().output.resolve())
