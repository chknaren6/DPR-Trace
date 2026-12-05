"""Extract only configured source PDFs from a nested sample archive."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile


def extract_manifest_sources(
    archive_path: Path,
    output_dir: Path,
    manifest_path: Path,
) -> list[Path]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    output_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    with ZipFile(archive_path) as outer:
        nested_archives = [
            item for item in outer.infolist()
            if not item.is_dir() and item.filename.lower().endswith(".zip")
        ]
        for source in manifest.get("sources", []):
            file_name = source["file_name"]
            archive_group = str(source["archive_group"]).casefold()
            matching_archives = [
                item for item in nested_archives
                if archive_group in item.filename.casefold()
            ]
            if len(matching_archives) != 1:
                raise ValueError(
                    f"Expected one configured nested archive for role {source['role']!r}; "
                    f"found {len(matching_archives)}."
                )
            nested_bytes = outer.read(matching_archives[0])
            with ZipFile(BytesIO(nested_bytes)) as nested:
                candidates = [
                    item for item in nested.infolist()
                    if not item.is_dir() and PurePosixPath(item.filename).name == file_name
                ]
                if len(candidates) != 1:
                    raise ValueError(
                        f"Expected one configured PDF for role {source['role']!r}; "
                        f"found {len(candidates)}."
                    )
                content = nested.read(candidates[0])

            digest = sha256(content).hexdigest()
            if digest != source["sha256"]:
                raise ValueError(
                    f"Source hash mismatch for role {source['role']!r}; extraction stopped."
                )
            destination = output_dir / file_name
            destination.write_bytes(content)
            print(f"Extracted configured source role={source['role']} sha256={digest}")
            extracted.append(destination)
    return extracted


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract only source PDFs declared in the DPR Trace source manifest."
    )
    parser.add_argument("archive", type=Path, help="Path to the downloaded outer sample ZIP")
    parser.add_argument(
        "--manifest", type=Path, default=Path("data/manifest.json"),
        help="Source manifest path (default: data/manifest.json)",
    )
    parser.add_argument(
        "--output", type=Path, default=Path("sample_data/private"),
        help="Private local output directory (excluded from Git and Docker)",
    )
    args = parser.parse_args()
    try:
        extract_manifest_sources(args.archive, args.output, args.manifest)
    except (BadZipFile, OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
