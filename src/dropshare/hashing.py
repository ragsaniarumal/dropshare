from __future__ import annotations

import hashlib
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path, block_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(block_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def chunk_manifest(path: str | Path, chunk_size: int):
    path = Path(path)
    chunk_size = int(chunk_size)
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    hashes = []
    sizes = []
    full = hashlib.sha256()

    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hashes.append(sha256_bytes(chunk))
            sizes.append(len(chunk))
            full.update(chunk)

    return {
        "filename": path.name,
        "file_size": path.stat().st_size,
        "file_sha256": full.hexdigest(),
        "chunk_size": chunk_size,
        "chunk_hashes": hashes,
        "chunk_sizes": sizes,
        "total_chunks": len(hashes),
    }


def read_chunk(path: str | Path, chunk_size: int, index: int) -> bytes:
    with open(path, "rb") as f:
        f.seek(int(index) * int(chunk_size))
        return f.read(int(chunk_size))
