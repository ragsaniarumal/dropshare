from dropshare.db import Database
from dropshare.hashing import chunk_manifest
from dropshare.storage import DropShareStore

def test_cannot_complete_with_missing_chunks(tmp_path):
    path = tmp_path / "x.bin"
    path.write_bytes(b"abcdefgh")
    store = DropShareStore(Database(tmp_path / "x.db"), tmp_path / "storage")
    manifest = chunk_manifest(path, 4)

    store.begin_upload(
        filename=manifest["filename"],
        file_size=manifest["file_size"],
        file_sha256=manifest["file_sha256"],
        chunk_size=manifest["chunk_size"],
        chunk_hashes=manifest["chunk_hashes"],
        chunk_sizes=manifest["chunk_sizes"],
        upload_id="u1",
    )

    try:
        store.complete_upload("u1")
        assert False
    except ValueError as exc:
        assert "incomplete" in str(exc)
