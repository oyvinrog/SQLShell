"""Resolve release metadata before building anything. Requires Python 3.11+."""
import os
from pathlib import Path
import re
import subprocess
import tomllib


def version_of(text):
    version = tomllib.loads(text)["project"]["version"]
    if not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}", version):
        raise ValueError(f"Expected a stable X.Y.Z version, got {version!r}")
    return version


def plan(event, ref, version, previous=None):
    if event == "push" and ref == "refs/heads/main":
        if version == previous:
            return False, False
        if tuple(map(int, version.split("."))) <= tuple(map(int, previous.split("."))):
            raise ValueError("Version must increase on main")
        return True, True
    if event == "release":
        if ref != f"refs/tags/v{version}":
            raise ValueError(f"Expected release tag v{version}, got {ref}")
        return True, True
    return True, False


def main():
    version = version_of(Path("pyproject.toml").read_text())
    for path, expected in [
        ("installer/linux/create_installer.sh", f'APP_VERSION="{version}"'),
        ("installer/windows/sqlshell_inno.iss", f'#define MyAppVersion "{version}"'),
    ]:
        if expected not in Path(path).read_text(encoding="utf-8").splitlines():
            raise ValueError(f"{path} disagrees with pyproject.toml. Run bump_version.py.")
    event, ref = os.environ["GITHUB_EVENT_NAME"], os.environ["GITHUB_REF"]
    previous = None
    if event == "push" and ref == "refs/heads/main":
        previous = version_of(subprocess.check_output(
            ["git", "show", os.environ["BEFORE"] + ":pyproject.toml"], text=True))
    build, publish = plan(event, ref, version, previous)
    if publish:
        tag = f"refs/tags/v{version}"
        if subprocess.run(["git", "show-ref", "--verify", "--quiet", tag]).returncode == 0:
            tagged = subprocess.check_output(["git", "rev-list", "-1", tag], text=True).strip()
            if tagged != os.environ["GITHUB_SHA"]:
                raise ValueError(f"v{version} already points to a different commit")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"version={version}", file=output)
        print(f"build={str(build).lower()}", file=output)
        print(f"publish={str(publish).lower()}", file=output)


if __name__ == "__main__":
    main()
