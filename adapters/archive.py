"""Local export formats retained by the source checkout."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from logondigest.config import local_path
from logondigest.reporting.files import private_file


def zip_paths(out_path: Path) -> tuple[Path, Path]:
    stem = str(out_path)
    if out_path.suffix.lower() == ".json":
        stem = stem[:-5]
    return Path(stem + ".zip"), Path(stem + "-extension.zip")


def write_zips(out_path: Path, text: str, schema_path: Path) -> None:
    payload, extension = zip_paths(out_path)
    schema = local_path(schema_path).read_bytes()
    for path, entry, contents in (
        (payload, out_path.name, text.encode("utf-8")),
        (extension, "schema.json", schema),
    ):
        with private_file(path) as output, ZipFile(output, "w", ZIP_DEFLATED) as archive:
            archive.writestr(entry, contents)
