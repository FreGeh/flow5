"""Generate Doxygen stage documentation from a verified solver source revision."""

import hashlib
import io
import re
import shutil
import subprocess
import tarfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from .source_seal import CORE_SOURCE_PATHS, DRIVER_SOURCE_PATHS, sha256_file

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "research/Doxyfile"
STAGE_ID = re.compile(r"[a-z][a-z0-9_.-]*")


@dataclass(frozen=True)
class StageDoc:
    title: str
    file: str
    line: int
    paragraphs: tuple[str, ...]
    formulas: tuple[str, ...]


@dataclass
class SourceDocs:
    identity: str
    files: dict[str, bytes] = field(default_factory=dict)
    stages: dict[str, list[StageDoc]] = field(default_factory=dict)
    notice: str = ""
    members: dict[str, StageDoc] = field(default_factory=dict)


def _safe_path(name: str) -> str:
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Unsafe source archive path: {name}")
    return path.as_posix()


def _files(archive: tarfile.TarFile) -> dict[str, bytes]:
    files = {}
    total = 0
    for member in archive:
        if not member.isfile():
            continue
        path = _safe_path(member.name)
        if path in files:
            raise ValueError(f"Duplicate source archive member: {path}")
        total += member.size
        if total > 64 * 1024 * 1024:
            raise ValueError("Source archive exceeds 64 MiB")
        data = archive.extractfile(member)
        if data is not None:
            files[path] = data.read()
    return files


def _read_sources(run: Path, build: dict) -> tuple[str, dict[str, bytes]]:
    snapshot = run / "inputs/build-sources.tar.gz"
    if expected := build.get("source_snapshot_sha256"):
        if not snapshot.is_file() or sha256_file(snapshot) != expected:
            raise ValueError(
                "Build source snapshot is missing or differs from its recorded hash"
            )
        with tarfile.open(snapshot) as archive:
            return f"Verified source snapshot {expected[:12]}", _files(archive)

    if build.get("dirty_worktree"):
        raise ValueError("The dirty build has no sealed source snapshot")
    revision = build.get("revision", "")
    if not re.fullmatch(r"[a-f0-9]{40,64}", revision) or not build.get("source_digest"):
        raise ValueError("This run has no sealed source revision")
    result = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "archive",
            revision,
            "--",
            *CORE_SOURCE_PATHS,
            *DRIVER_SOURCE_PATHS,
        ],
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            f"Sealed revision {revision[:12]} is unavailable in this checkout"
        )
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
        files = _files(archive)
    digest = hashlib.sha256()
    for path, data in sorted(files.items()):
        if any(
            path == prefix or path.startswith(prefix + "/")
            for prefix in CORE_SOURCE_PATHS
        ):
            digest.update(f"{path}\0{hashlib.sha256(data).hexdigest()}\n".encode())
    if digest.hexdigest() != build["source_digest"] or any(
        name not in files or hashlib.sha256(files[name]).hexdigest() != checksum
        for name, checksum in build.get("driver_sources", {}).items()
    ):
        raise ValueError("Archived source content differs from the solver build seal")
    return f"Verified Git revision {revision[:12]}", files


def _plain(node: ET.Element) -> str:
    if node.tag in {"xrefsect", "formula"}:
        return ""
    return (node.text or "") + "".join(
        _plain(child) + (child.tail or "") for child in node
    )


RELATED_MEMBERS = {
    "Panel3::scalarProductDoubletVelocity",
    "Panel3::doubletBasisVelocity",
    "P3LinAnalysis::makeWakeMatrixBlock",
    "P3LinAnalysis::scalarProductWake",
    "P3UniAnalysis::makeWakeMatrixBlock",
}


def read_doxygen(
    xml_dir: Path,
    members: dict[str, StageDoc] | None = None,
) -> dict[str, list[StageDoc]]:
    stages: dict[str, list[StageDoc]] = {}
    for path in sorted(xml_dir.glob("*.xml")):
        for member in ET.parse(path).iter("memberdef"):
            sections = member.findall("briefdescription") + member.findall(
                "detaileddescription"
            )
            ids = set()
            for section in sections:
                for xref in section.iter("xrefsect"):
                    if xref.findtext("xreftitle") != "Flow stage":
                        continue
                    words = "".join(xref.itertext()).removeprefix("Flow stage").split()
                    if words and STAGE_ID.fullmatch(words[0]):
                        ids.add(words[0])
            location = member.find("location")
            name = member.findtext("qualifiedname") or ""
            if (
                (not ids and name not in RELATED_MEMBERS)
                or location is None
                or not location.get("file")
            ):
                continue
            doc = StageDoc(
                title=member.findtext("definition")
                or member.findtext("name")
                or "Source documentation",
                file=location.get("bodyfile") or location.attrib["file"],
                line=int(location.get("bodystart") or location.get("line", "1")),
                paragraphs=tuple(
                    text
                    for section in sections
                    for paragraph in section.findall("para")
                    if (text := " ".join(_plain(paragraph).split()))
                ),
                formulas=tuple(
                    "".join(formula.itertext()).strip()
                    for section in sections
                    for formula in section.iter("formula")
                ),
            )
            if members is not None and name in RELATED_MEMBERS:
                members[name] = doc
            for stage in sorted(ids):
                bucket = stages.setdefault(stage, [])
                if doc not in bucket:
                    bucket.append(doc)
    return stages


def documentation(run: Path, manifest: dict) -> SourceDocs:
    try:
        identity, files = _read_sources(run, manifest.get("solver_build", {}))
    except (OSError, ValueError, tarfile.TarError) as error:
        return SourceDocs("Source identity unavailable", notice=str(error))
    if shutil.which("doxygen") is None:
        return SourceDocs(
            identity, files, notice="Install Doxygen to include source-backed formulas"
        )
    with TemporaryDirectory(prefix="flow5-doxygen-") as directory:
        root = Path(directory)
        for name, data in files.items():
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        result = subprocess.run(
            ["doxygen", str(CONFIG)],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        xml = root / "xml"
        if result.returncode or not (xml / "index.xml").is_file():
            return SourceDocs(
                identity,
                files,
                notice=f"Doxygen could not generate XML. {result.stderr.strip()}",
            )
        members: dict[str, StageDoc] = {}
        stages = read_doxygen(xml, members)
    note = "" if stages else "This source revision has no Doxygen stage annotations"
    return SourceDocs(identity, files, stages, note, members)
