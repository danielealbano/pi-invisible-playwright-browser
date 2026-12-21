from pathlib import Path

import pytest

from pi_invisible_playwright_browser.errors import ErrorCode, ServerError
from pi_invisible_playwright_browser.uploads import validate_upload_paths


def test_validate_upload_paths_accepts_existing_absolute_files(tmp_path: Path) -> None:
    upload = tmp_path / "data.txt"
    upload.write_text("payload")
    assert validate_upload_paths([str(upload)]) == [upload]


def test_validate_upload_paths_rejects_empty_list(tmp_path: Path) -> None:
    with pytest.raises(ServerError) as excinfo:
        validate_upload_paths([])
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


@pytest.mark.parametrize("raw", ["", "relative.txt"])
def test_validate_upload_paths_rejects_empty_or_relative_paths(tmp_path: Path, raw: str) -> None:
    with pytest.raises(ServerError) as excinfo:
        validate_upload_paths([raw])
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


def test_validate_upload_paths_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ServerError) as excinfo:
        validate_upload_paths([str(tmp_path / "missing.txt")])
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


def test_validate_upload_paths_rejects_directories(tmp_path: Path) -> None:
    with pytest.raises(ServerError) as excinfo:
        validate_upload_paths([str(tmp_path)])
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
