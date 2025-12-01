from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .db import Database
from .storage import DropShareStore


class UploadStart(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    file_size: int = Field(ge=0)
    file_sha256: str = Field(min_length=64, max_length=64)
    chunk_size: int = Field(gt=0)
    chunk_hashes: list[str]
    chunk_sizes: list[int]


def create_app(
    database_path: str | None = None,
    storage_root: str | None = None,
):
    db_path = database_path or os.environ.get(
        "DROPSHARE_DB",
        "data/dropshare.db",
    )
    root = storage_root or os.environ.get(
        "DROPSHARE_STORAGE",
        "data/storage",
    )

    store = DropShareStore(Database(db_path), root)

    app = FastAPI(
        title="DropShare",
        version="1.0.0",
        description="Resumable chunked file transfer with integrity verification.",
    )

    @app.post("/uploads")
    def begin_upload(body: UploadStart):
        try:
            return store.begin_upload(
                filename=body.filename,
                file_size=body.file_size,
                file_sha256=body.file_sha256,
                chunk_size=body.chunk_size,
                chunk_hashes=body.chunk_hashes,
                chunk_sizes=body.chunk_sizes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/uploads/{upload_id}")
    def upload_status(upload_id: str):
        status = store.status(upload_id)
        if status is None:
            raise HTTPException(status_code=404, detail="upload not found")
        return status

    @app.put("/uploads/{upload_id}/chunks/{chunk_index}")
    async def upload_chunk(upload_id: str, chunk_index: int, request: Request):
        body = await request.body()
        try:
            return store.put_chunk(upload_id, chunk_index, body)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/uploads/{upload_id}/complete")
    def complete_upload(upload_id: str):
        try:
            return store.complete_upload(upload_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/files/{file_sha256}")
    def download_file(file_sha256: str):
        path = store.file_path(file_sha256)
        if path is None:
            raise HTTPException(status_code=404, detail="file not found")
        return FileResponse(path)

    @app.get("/stats/chunks")
    def chunk_stats():
        return store.chunk_stats()

    return app


app = create_app()
