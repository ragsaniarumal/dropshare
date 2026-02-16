from dropshare.db import Database
from dropshare.hashing import chunk_manifest, read_chunk
from dropshare.storage import DropShareStore

def fields(manifest):
    return {
        k: manifest[k]
        for k in (
            "filename", "file_size", "file_sha256",
            "chunk_size", "chunk_hashes", "chunk_sizes"
        )
    }

def test_resume_reports_only_missing_chunks(tmp_path):
    path = tmp_path / "x.bin"
    path.write_bytes(
        b"A" * 4 +
        b"B" * 4 +
        b"C" * 4 +
        b"D" * 4
    )
    store = DropShareStore(Database(tmp_path / "x.db"), tmp_path / "storage")
    manifest = chunk_manifest(path, 4)
    store.begin_upload(**fields(manifest), upload_id="u1")

    store.put_chunk("u1", 0, read_chunk(path, 4, 0))
    store.put_chunk("u1", 1, read_chunk(path, 4, 1))

    status = store.status("u1")
    assert status["received_chunks"] == [0, 1]
    assert status["missing_chunks"] == [2, 3]

def test_second_identical_upload_requires_no_chunks(tmp_path):
    path = tmp_path / "x.bin"
    path.write_bytes(b"A" * 4 + b"B" * 4)
    store = DropShareStore(Database(tmp_path / "x.db"), tmp_path / "storage")
    manifest = chunk_manifest(path, 4)

    store.begin_upload(**fields(manifest), upload_id="u1")
    for index in range(2):
        store.put_chunk("u1", index, read_chunk(path, 4, index))
    store.complete_upload("u1")

    second = store.begin_upload(**fields(manifest), upload_id="u2")
    assert second["missing_count"] == 0
    assert second["received_count"] == 2
    store.complete_upload("u2")

def test_duplicate_chunk_content_satisfies_all_matching_indices(tmp_path):
    path = tmp_path / "x.bin"
    path.write_bytes(b"ABCDABCD")
    store = DropShareStore(Database(tmp_path / "x.db"), tmp_path / "storage")
    manifest = chunk_manifest(path, 4)

    store.begin_upload(**fields(manifest), upload_id="u1")
    store.put_chunk("u1", 0, b"ABCD")

    status = store.status("u1")
    assert status["missing_count"] == 0
