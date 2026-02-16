from dropshare.db import Database
from dropshare.hashing import chunk_manifest, read_chunk, sha256_file
from dropshare.storage import DropShareStore

def make_store(tmp_path):
    return DropShareStore(
        Database(tmp_path / "x.db"),
        tmp_path / "storage",
    )

def test_end_to_end_completion(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"A" * 10 + b"B" * 10 + b"C" * 5)

    store = make_store(tmp_path)
    manifest = chunk_manifest(source, 10)
    status = store.begin_upload(
        **{k: manifest[k] for k in (
            "filename", "file_size", "file_sha256",
            "chunk_size", "chunk_hashes", "chunk_sizes"
        )},
        upload_id="u1",
    )

    assert status["missing_count"] == 3

    for index in status["missing_chunks"]:
        store.put_chunk("u1", index, read_chunk(source, 10, index))

    result = store.complete_upload("u1")
    assert sha256_file(result["path"]) == manifest["file_sha256"]
    assert store.status("u1")["status"] == "complete"

def test_corrupted_chunk_is_rejected(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"abcdefgh")

    store = make_store(tmp_path)
    manifest = chunk_manifest(source, 8)
    store.begin_upload(
        **{k: manifest[k] for k in (
            "filename", "file_size", "file_sha256",
            "chunk_size", "chunk_hashes", "chunk_sizes"
        )},
        upload_id="u1",
    )

    try:
        store.put_chunk("u1", 0, b"abcdxxxx")
        assert False, "corruption should be rejected"
    except ValueError as exc:
        assert "checksum mismatch" in str(exc)
