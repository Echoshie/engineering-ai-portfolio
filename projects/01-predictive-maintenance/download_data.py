"""Download the UCI AI4I 2020 dataset and extract only the CSV into data/."""

import io
import urllib.request
import zipfile
from pathlib import Path

URL = (
    "https://archive.ics.uci.edu/static/public/601/"
    "ai4i+2020+predictive+maintenance+dataset.zip"
)
CSV_NAME = "ai4i2020.csv"
DATA_DIR = Path(__file__).resolve().parent / "data"
MAX_BYTES = 20 * 1024 * 1024  # the real files are far smaller


def extract_csv(zip_bytes: bytes, dest_dir: Path) -> Path:
    """Write the CSV member to dest_dir; every other archive member is ignored."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        info = archive.getinfo(CSV_NAME)  # KeyError if the CSV is missing
        if info.file_size > MAX_BYTES:
            raise ValueError(f"{CSV_NAME} is unexpectedly large: {info.file_size} bytes")
        content = archive.read(info)
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / CSV_NAME  # fixed name, never a path taken from the archive
    target.write_bytes(content)
    return target


def main() -> None:
    with urllib.request.urlopen(URL, timeout=60) as response:
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("Download is unexpectedly large")
    print(f"Saved {extract_csv(payload, DATA_DIR)}")


if __name__ == "__main__":
    main()
