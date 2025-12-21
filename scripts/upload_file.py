#!/usr/bin/env python
from __future__ import annotations

import argparse
import json

from dropshare.client import DropShareClient


def main():
    p = argparse.ArgumentParser()
    p.add_argument("path")
    p.add_argument("--server", default="http://127.0.0.1:8080")
    p.add_argument("--chunk-size", type=int, default=1024 * 1024)
    p.add_argument("--parallel", type=int, default=4)
    p.add_argument("--resume-upload-id")
    p.add_argument(
        "--stop-after-chunks",
        type=int,
        help="Upload only this many currently missing chunks, then exit.",
    )
    args = p.parse_args()

    client = DropShareClient(
        args.server,
        parallel_uploads=args.parallel,
    )

    if args.resume_upload_id:
        upload_id = args.resume_upload_id
        status = client.status(upload_id)
        chunk_size = int(status["chunk_size"])
        print(json.dumps(status, indent=2))
    else:
        manifest, status = client.begin(
            args.path,
            args.chunk_size,
        )
        upload_id = status["id"]
        chunk_size = manifest["chunk_size"]
        print(f"upload_id={upload_id}")
        print(f"deduplicated_chunks={status['received_count']}")

    transferred = client.upload_missing(
        args.path,
        upload_id,
        chunk_size=chunk_size,
        max_chunks=args.stop_after_chunks,
    )
    print(json.dumps(transferred, indent=2))

    if transferred["remaining"] == 0:
        result = client.complete(upload_id)
        print(json.dumps(result, indent=2))
    else:
        print(
            "Upload intentionally incomplete. Resume with "
            f"--resume-upload-id {upload_id}"
        )


if __name__ == "__main__":
    main()
