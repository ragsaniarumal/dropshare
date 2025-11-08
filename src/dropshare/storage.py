from __future__ import annotations

import os
import tempfile
import time
import uuid
from pathlib import Path

from .db import Database
from .hashing import sha256_bytes, sha256_file


class DropShareStore:
    def __init__(self, db: Database, storage_root: str | Path, clock=time.time):
        self.db = db
        self.root = Path(storage_root)
        self.chunks_dir = self.root / "chunks"
        self.files_dir = self.root / "files"
        self.chunks_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.clock = clock

    def _chunk_path(self, digest: str):
        return self.chunks_dir / digest[:2] / digest

    def _file_path(self, digest: str):
        return self.files_dir / digest[:2] / digest

    def begin_upload(
        self,
        *,
        filename: str,
        file_size: int,
        file_sha256: str,
        chunk_size: int,
        chunk_hashes: list[str],
        chunk_sizes: list[int],
        upload_id: str | None = None,
    ):
        if len(chunk_hashes) != len(chunk_sizes):
            raise ValueError("chunk_hashes and chunk_sizes length mismatch")
        if sum(int(x) for x in chunk_sizes) != int(file_size):
            raise ValueError("chunk sizes do not sum to file size")

        upload_id = upload_id or str(uuid.uuid4())
        now = float(self.clock())

        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT INTO uploads(
                        id, filename, file_size, file_sha256,
                        chunk_size, total_chunks, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'active', ?)
                    """,
                    (
                        upload_id,
                        filename,
                        int(file_size),
                        file_sha256,
                        int(chunk_size),
                        len(chunk_hashes),
                        now,
                    ),
                )

                existing = {
                    str(row["sha256"])
                    for row in conn.execute(
                        "SELECT sha256, relative_path FROM chunks"
                    ).fetchall()
                    if (self.root / str(row["relative_path"])).exists()
                }

                for index, (digest, size) in enumerate(zip(chunk_hashes, chunk_sizes)):
                    conn.execute(
                        """
                        INSERT INTO upload_manifest(
                            upload_id, chunk_index, chunk_sha256,
                            chunk_size, received
                        )
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            upload_id,
                            index,
                            digest,
                            int(size),
                            1 if digest in existing else 0,
                        ),
                    )

                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        return self.status(upload_id)

    def status(self, upload_id: str):
        with self.db.connect() as conn:
            upload = conn.execute(
                "SELECT * FROM uploads WHERE id=?",
                (upload_id,),
            ).fetchone()
            if upload is None:
                return None

            rows = conn.execute(
                """
                SELECT chunk_index, chunk_sha256, chunk_size, received
                FROM upload_manifest
                WHERE upload_id=?
                ORDER BY chunk_index
                """,
                (upload_id,),
            ).fetchall()

        received = [int(r["chunk_index"]) for r in rows if r["received"]]
        missing = [int(r["chunk_index"]) for r in rows if not r["received"]]
        return {
            **dict(upload),
            "received_chunks": received,
            "missing_chunks": missing,
            "received_count": len(received),
            "missing_count": len(missing),
        }

    def put_chunk(self, upload_id: str, index: int, data: bytes):
        index = int(index)
        actual = sha256_bytes(data)
        now = float(self.clock())

        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT chunk_sha256, chunk_size, received
                FROM upload_manifest
                WHERE upload_id=? AND chunk_index=?
                """,
                (upload_id, index),
            ).fetchone()

        if row is None:
            raise KeyError("unknown upload or chunk index")

        expected = str(row["chunk_sha256"])
        expected_size = int(row["chunk_size"])
        if len(data) != expected_size:
            raise ValueError(
                f"chunk size mismatch: expected {expected_size}, got {len(data)}"
            )
        if actual != expected:
            raise ValueError(
                f"chunk checksum mismatch: expected {expected}, got {actual}"
            )

        target = self._chunk_path(actual)
        target.parent.mkdir(parents=True, exist_ok=True)

        if not target.exists():
            fd, temp_name = tempfile.mkstemp(
                prefix="chunk-",
                dir=str(target.parent),
            )
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                try:
                    os.replace(temp_name, target)
                except FileExistsError:
                    os.unlink(temp_name)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)

        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO chunks(
                        sha256, size, relative_path, created_at
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        actual,
                        len(data),
                        str(target.relative_to(self.root)),
                        now,
                    ),
                )
                conn.execute(
                    """
                    UPDATE upload_manifest
                    SET received=1
                    WHERE chunk_sha256=?
                    """,
                    (actual,),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        return {
            "chunk_index": index,
            "sha256": actual,
            "stored": True,
        }

    def complete_upload(self, upload_id: str):
        status = self.status(upload_id)
        if status is None:
            raise KeyError("upload not found")
        if status["missing_count"]:
            raise ValueError(
                f"upload incomplete: {status['missing_count']} chunks missing"
            )

        digest = status["file_sha256"]
        final_path = self._file_path(digest)
        final_path.parent.mkdir(parents=True, exist_ok=True)

        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT chunk_index, chunk_sha256
                FROM upload_manifest
                WHERE upload_id=?
                ORDER BY chunk_index
                """,
                (upload_id,),
            ).fetchall()

        if not final_path.exists():
            fd, temp_name = tempfile.mkstemp(
                prefix="assemble-",
                dir=str(final_path.parent),
            )
            try:
                with os.fdopen(fd, "wb") as out:
                    for row in rows:
                        chunk_path = self._chunk_path(str(row["chunk_sha256"]))
                        if not chunk_path.exists():
                            raise FileNotFoundError(chunk_path)
                        with chunk_path.open("rb") as part:
                            while True:
                                block = part.read(1024 * 1024)
                                if not block:
                                    break
                                out.write(block)
                    out.flush()
                    os.fsync(out.fileno())

                assembled_hash = sha256_file(temp_name)
                if assembled_hash != digest:
                    raise ValueError(
                        f"final checksum mismatch: expected {digest}, got {assembled_hash}"
                    )

                os.replace(temp_name, final_path)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)

        if final_path.stat().st_size != int(status["file_size"]):
            raise ValueError("assembled file size mismatch")

        now = float(self.clock())
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO files(
                        sha256, size, relative_path, created_at
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        digest,
                        int(status["file_size"]),
                        str(final_path.relative_to(self.root)),
                        now,
                    ),
                )
                conn.execute(
                    """
                    UPDATE uploads
                    SET status='complete', completed_at=?
                    WHERE id=?
                    """,
                    (now, upload_id),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        return {
            "upload_id": upload_id,
            "file_sha256": digest,
            "size": int(status["file_size"]),
            "path": str(final_path),
            "status": "complete",
        }

    def file_path(self, digest: str):
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT relative_path FROM files WHERE sha256=?",
                (digest,),
            ).fetchone()
        if row is None:
            return None
        path = self.root / str(row["relative_path"])
        return path if path.exists() else None

    def chunk_stats(self):
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS chunks,
                       COALESCE(SUM(size), 0) AS bytes
                FROM chunks
                """
            ).fetchone()
        return {"chunks": int(row["chunks"]), "bytes": int(row["bytes"])}
