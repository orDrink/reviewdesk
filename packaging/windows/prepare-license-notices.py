"""Stage redistribution notices from the interpreter and installed build packages."""

from importlib.metadata import distributions
import json
from pathlib import Path
import re
import shutil
import sys


PACKAGING = Path(__file__).resolve().parent
PROJECT = PACKAGING.parent.parent
BUNDLE = PROJECT / "dist" / "windows-app" / "ReviewDesk"
NOTICES = BUNDLE / "licenses"
NATIVE = {"bzip2", "libffi", "openssl", "sqlite", "tk", "xz", "zlib"}


def copy_notice(source, directory, filename=None):
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (filename or source.name)
    shutil.copyfile(source, target)
    return target.relative_to(BUNDLE).as_posix()


def distribution_notices():
    rows = []
    for distribution in sorted(distributions(), key=lambda item: (item.metadata.get("Name") or "").casefold()):
        name = distribution.metadata.get("Name")
        if not name or name.casefold() == "pip":
            continue
        version = distribution.version
        location = NOTICES / "python-packages" / f"{name}-{version}"
        notices = []
        for entry in distribution.files or ():
            in_metadata = any(part.casefold().endswith(".dist-info") for part in entry.parts[:-1])
            reportlab_font = name.casefold() == "reportlab" and entry.parts[:2] == ("reportlab", "fonts")
            if (not (in_metadata or reportlab_font)
                    or not any(marker in entry.name.casefold() for marker in ("license", "copying", "notice", "authors"))):
                continue
            candidate = Path(distribution.locate_file(entry))
            if candidate.is_file():
                notices.append(copy_notice(candidate, location))
        if name.casefold() == "proxy_tools" and not notices:
            notices.append("licenses/upstream/proxy-tools-0.1.0-LICENSE.txt")
        rows.append(f"- {name} {version}: " + (", ".join(notices) or "see the publisher's distribution metadata"))
    return rows


def interpreter_notices():
    base = Path(sys.base_prefix)
    license_text = next((path for path in (base / "LICENSE_PYTHON.txt", base / "LICENSE.txt")
                         if path.is_file()), None)
    if license_text is None:
        raise SystemExit("The Python distribution license is missing from the build interpreter.")
    interpreter = copy_notice(license_text, NOTICES / "runtime", "Python-LICENSE.txt")
    rows = [f"- Python {sys.version.split()[0]}: {interpreter}"]
    for metadata in sorted((base / "conda-meta").glob("*.json")):
        package = metadata.name.split("-", 1)[0]
        if package not in NATIVE:
            continue
        record = json.loads(metadata.read_text(encoding="utf-8"))
        source_dir = ((record.get("link") or {}).get("source") or "")
        paths = []
        if source_dir:
            license_dir = Path(source_dir) / "info" / "licenses"
            for notice in sorted(license_dir.rglob("*")):
                if notice.is_file():
                    paths.append(copy_notice(notice, NOTICES / "runtime" / f"{package}-{record['version']}"
                                             / notice.parent.relative_to(license_dir)))
        rows.append(f"- {package} {record['version']}: " + (", ".join(paths) or "see the upstream notices below"))
    return rows


def stage_notices():
    if not (BUNDLE / "ReviewDesk.exe").is_file():
        raise SystemExit("Build the desktop bundle before staging redistribution notices.")
    version_source = (PROJECT / "reviewdesk" / "__init__.py").read_text(encoding="utf-8")
    version = re.search(r'__version__\s*=\s*"(\d+\.\d+\.\d+)"', version_source)
    if version is None:
        raise SystemExit("ReviewDesk version is not in the expected format.")
    copy_notice(PROJECT / "LICENSE", BUNDLE)
    # All upstream texts in this source directory are part of the release record.
    sources = sorted(path for path in (PACKAGING / "licenses").iterdir() if path.is_file())
    upstream_rows = ["- " + copy_notice(path, NOTICES / "upstream") for path in sources]
    python_rows = distribution_notices()
    runtime_rows = interpreter_notices()
    source_links = [
        f"- ReviewDesk {version[1]} source and build scripts: ReviewDesk-v{version[1]}-source.zip or the matching checkout.",
        "  Project repository: https://github.com/orDrink/reviewdesk",
        "- PyMuPDF 1.28.2 source archive: pymupdf-1.28.2.tar.gz",
        "  https://pypi.org/project/pymupdf/1.28.2/#files",
        "- MuPDF 1.28.2 source archive: mupdf-1.28.2-source.tar.gz",
        "  https://mupdf.com/downloads/archive/mupdf-1.28.2-source.tar.gz",
        "- Python source: https://www.python.org/downloads/",
        "- PyInstaller source (bootloader exception in the included COPYING.txt): https://github.com/pyinstaller/pyinstaller",
        "- SQLite public-domain notice: https://sqlite.org/copyright.html",
        "- Microsoft WebView2 SDK 1.0.3856.49 license: https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49/License",
        "- Inno Setup installer tools: https://jrsoftware.org/isinfo.php",
    ]
    contents = [
        "ReviewDesk Third-Party Notices",
        "",
        "ReviewDesk's license is in LICENSE. Third-party components keep their original licenses.",
        "PyMuPDF and MuPDF are redistributed here under the GNU Affero General Public License v3.",
        "",
        "Corresponding sources and upstream references",
        *source_links,
        "",
        "Included upstream notices",
        *upstream_rows,
        "",
        "Python runtime and build components",
        *runtime_rows,
        *python_rows,
        "",
    ]
    (NOTICES / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(contents), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    stage_notices()
