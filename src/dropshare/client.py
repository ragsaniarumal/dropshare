from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

from .hashing import chunk_manifest, read_chunk


class DropShareClient:
    def __init__(
        self,
        base_url: str,
        *,
        parallel_uploads: int = 4,
        timeout_seconds: float = 30.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.parallel_uploads = int(parallel_uploads)
        self.timeout_seconds = float(timeout_seconds)

    def begin(self, path: str | Path, chunk_size: int):
        manifest = chunk_manifest(path, chunk_size)
        response = httpx.post(
            f"{self.base_url}/uploads",
            json=manifest,
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return manifest, response.json()

    def status(self, upload_id: str):
        response = httpx.get(
            f"{self.base_url}/uploads/{upload_id}",
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return response.json()

    def _upload_one(self, path, upload_id, chunk_size, index):
        data = read_chunk(path, chunk_size, index)
        response = httpx.put(
            f"{self.base_url}/uploads/{upload_id}/chunks/{index}",
            content=data,
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return index, len(data)

    def upload_missing(
        self,
        path: str | Path,
        upload_id: str,
        *,
        chunk_size: int,
        missing_indices: list[int] | None = None,
        max_chunks: int | None = None,
    ):
        status = self.status(upload_id)
        missing = (
            list(status["missing_chunks"])
            if missing_indices is None
            else list(missing_indices)
        )
        if max_chunks is not None:
            missing = missing[: int(max_chunks)]

        uploaded_bytes = 0
        uploaded_chunks = 0

        with ThreadPoolExecutor(max_workers=self.parallel_uploads) as pool:
            futures = [
                pool.submit(
                    self._upload_one,
                    path,
                    upload_id,
                    chunk_size,
                    index,
                )
                for index in missing
            ]
            for future in as_completed(futures):
                _, size = future.result()
                uploaded_bytes += size
                uploaded_chunks += 1

        return {
            "uploaded_chunks": uploaded_chunks,
            "uploaded_bytes": uploaded_bytes,
            "remaining": self.status(upload_id)["missing_count"],
        }

    def complete(self, upload_id: str):
        response = httpx.post(
            f"{self.base_url}/uploads/{upload_id}/complete",
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return response.json()
