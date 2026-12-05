"""Extract only the two PDFs used by this prototype from NHAI's nested ZIP."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile


TARGETS = (
    (
        "reports",
        "NH 753B Draft DPR (Main Report)-R1.pdf",
    ),
    (
        "technical schedules",
        "Schedule B (NH-753B).pdf",
    ),
)


def extract_selected_pdfs(archive_path: Path, output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    with ZipFile(archive_path) as outer:
        zip_entries = [
            item for item in outer.infolist()
            if not item.is_dir() and item.filename.lower().endswith(".zip")
        ]
        for category, pdf_name in TARGETS:
            matches = [
                item for item in zip_entries
                if category in item.filename.lower()
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"Expected one nested ZIP for {category!r}; found {len(matches)}."
                )
            nested_bytes = outer.read(matches[0])
            with ZipFile(BytesIO(nested_bytes)) as nested:
                pdf_matches = [
                    item for item in nested.infolist()
                    if not item.is_dir()
                    and PurePosixPath(item.filename).name == pdf_name
                ]
                if len(pdf_matches) != 1:
                    raise ValueError(
                        f"Expected one {pdf_name!r} inside {matches[0].filename}; "
                        f"found {len(pdf_matches)}."
                    )
                content = nested.read(pdf_matches[0])
            destination = output_dir / pdf_name
            destination.write_bytes(content)
            digest = sha256(content).hexdigest()
            print(f"Extracted {destination}  SHA-256 {digest}")
            extracted.append(destination)
    return extracted


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Extract only the Main Report and Schedule B PDFs needed by DPR Trace. "
            "The other sample archives are left untouched."
        )
    )
    parser.add_argument("archive", type=Path, help="Path to the downloaded outer sample ZIP")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("sample_data/private"),
        help="Local output folder (default: sample_data/private; excluded from Git/Docker)",
    )
    args = parser.parse_args()
    try:
        extract_selected_pdfs(args.archive, args.output)
    except (BadZipFile, OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
