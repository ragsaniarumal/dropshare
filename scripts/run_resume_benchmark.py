#!/usr/bin/env python
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile

from dropshare.db import Database
from dropshare.hashing import chunk_manifest, read_chunk, sha256_bytes, sha256_file
from dropshare.storage import DropShareStore


def make_file(path: Path, chunks: int = 32, chunk_size: int = 1024 * 1024):
    with path.open("wb") as f:
        for index in range(chunks):
            f.write(bytes([index % 251]) * chunk_size)


def upload_indices(store, path, upload_id, chunk_size, indices, workers=8):
    def send(index):
        data = read_chunk(path, chunk_size, index)
        store.put_chunk(upload_id, index, data)
        return len(data)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return sum(pool.map(send, indices))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    args = p.parse_args()

    chunk_size = 1024 * 1024
    chunks = 32
    first_phase_chunks = 23

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        source = tmp / "large-demo.bin"
        make_file(source, chunks=chunks, chunk_size=chunk_size)

        db = Database(tmp / "dropshare.db")
        store = DropShareStore(db, tmp / "storage")

        manifest = chunk_manifest(source, chunk_size)

        first = store.begin_upload(
            filename=manifest["filename"],
            file_size=manifest["file_size"],
            file_sha256=manifest["file_sha256"],
            chunk_size=manifest["chunk_size"],
            chunk_hashes=manifest["chunk_hashes"],
            chunk_sizes=manifest["chunk_sizes"],
            upload_id="resume-demo",
        )

        phase1_indices = list(range(first_phase_chunks))
        phase1_bytes = upload_indices(
            store,
            source,
            "resume-demo",
            chunk_size,
            phase1_indices,
        )

        interrupted = store.status("resume-demo")
        missing_after_disconnect = list(interrupted["missing_chunks"])

        resume_bytes = upload_indices(
            store,
            source,
            "resume-demo",
            chunk_size,
            missing_after_disconnect,
        )

        completed = store.complete_upload("resume-demo")
        reconstructed_hash = sha256_file(completed["path"])

        # Starting the same file again should need zero network chunks because
        # all chunk hashes are already present in content-addressed storage.
        second = store.begin_upload(
            filename="second-copy.bin",
            file_size=manifest["file_size"],
            file_sha256=manifest["file_sha256"],
            chunk_size=manifest["chunk_size"],
            chunk_hashes=manifest["chunk_hashes"],
            chunk_sizes=manifest["chunk_sizes"],
            upload_id="dedup-demo",
        )
        second_complete = store.complete_upload("dedup-demo")

        # Integrity check: create a new one-chunk upload and intentionally send
        # different bytes from the declared hash.
        expected_chunk = b"A" * chunk_size
        corrupt_manifest_hash = sha256_bytes(expected_chunk)
        store.begin_upload(
            filename="corrupt-demo.bin",
            file_size=chunk_size,
            file_sha256=corrupt_manifest_hash,
            chunk_size=chunk_size,
            chunk_hashes=[corrupt_manifest_hash],
            chunk_sizes=[chunk_size],
            upload_id="corrupt-demo",
        )

        corruption_rejected = False
        try:
            store.put_chunk(
                "corrupt-demo",
                0,
                b"B" * chunk_size,
            )
        except ValueError:
            corruption_rejected = True

        naive_restart_bytes = manifest["file_size"]
        saved_bytes = naive_restart_bytes - resume_bytes
        saved_fraction = (
            saved_bytes / naive_restart_bytes
            if naive_restart_bytes
            else 0.0
        )

        summary = {
            "benchmark_type": "controlled local resumable-transfer correctness benchmark",
            "file_size_bytes": manifest["file_size"],
            "chunk_size_bytes": chunk_size,
            "total_chunks": chunks,
            "first_phase_uploaded_chunks": first_phase_chunks,
            "first_phase_uploaded_bytes": phase1_bytes,
            "missing_chunks_after_disconnect": len(missing_after_disconnect),
            "resume_uploaded_bytes": resume_bytes,
            "naive_restart_uploaded_bytes": naive_restart_bytes,
            "bytes_avoided_on_resume": saved_bytes,
            "fraction_of_restart_bytes_avoided": round(saved_fraction, 6),
            "final_sha256_matches_source": (
                reconstructed_hash == manifest["file_sha256"]
            ),
            "second_identical_upload_missing_chunks": second["missing_count"],
            "second_identical_upload_network_bytes_required": 0 if second["missing_count"] == 0 else None,
            "second_identical_upload_completed": second_complete["status"] == "complete",
            "corrupted_chunk_rejected": corruption_rejected,
            "chunk_store": store.chunk_stats(),
            "scope_note": (
                "The benchmark runs against the real SQLite metadata layer and content-addressed "
                "filesystem store, but calls the storage service directly rather than measuring "
                "internet throughput. It validates resume, integrity and deduplication semantics."
            ),
        }

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
