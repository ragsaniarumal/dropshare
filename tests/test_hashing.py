from dropshare.hashing import chunk_manifest, read_chunk, sha256_bytes

def test_manifest_and_chunk_reads(tmp_path):
    path = tmp_path / "x.bin"
    path.write_bytes(b"abcdefghij")
    manifest = chunk_manifest(path, 4)

    assert manifest["total_chunks"] == 3
    assert manifest["chunk_sizes"] == [4, 4, 2]
    assert read_chunk(path, 4, 1) == b"efgh"
    assert manifest["chunk_hashes"][0] == sha256_bytes(b"abcd")
