# DropShare - Resumable Large-File Transfer System

**Resumable large-file transfer with chunk integrity and content deduplication**

DropShare asks:

> **If a multi-gigabyte upload disconnects near the end, why should the client send the entire file again?**

The project implements a resumable chunk protocol instead of treating file upload as one indivisible HTTP request.

## Architecture

```text
Large file
   ↓
split into chunks
   ↓
SHA-256 manifest
   ↓
POST manifest
   ↓
server returns missing chunks
   ↓
parallel chunk upload
   ↓
per-chunk verification
   ↓
ordered assembly
   ↓
whole-file SHA-256 verification
```

Server state:

```text
SQLite
├── uploads
├── ordered upload manifest
├── chunk metadata
└── completed files

filesystem
├── content-addressed chunks
└── completed files
```

## Resume

Suppose 23 of 32 chunks arrived before the connection disappeared:

```text
0  1  2  ... 22   23 24 ... 31
✓  ✓  ✓      ✓     ✗  ✗      ✗
```

After reconnecting:

```text
GET upload status
        ↓
missing = [23 ... 31]
        ↓
upload only those chunks
```

Already verified content is not retransmitted.

## Chunk integrity

The server knows each expected chunk hash from the manifest.

For every request:

```text
check byte length
      ↓
SHA256(body)
      ↓
compare with expected SHA256
      ↓
store only if valid
```

A corrupted chunk remains missing.

## Final integrity

Individual chunk verification is not enough.

At completion, DropShare assembles chunks in manifest order and calculates:

```text
SHA256(reconstructed file)
```

The upload becomes complete only if it exactly matches the original full-file hash.

## Content-addressed deduplication

Chunks are stored by hash:

```text
chunks/<hash>
```

So identical bytes are stored once.

If another upload contains a chunk already present:

```text
manifest says chunk hash = abc...
             ↓
chunk abc... already exists
             ↓
mark received
             ↓
0 network bytes for that chunk
```

This also handles repeated identical chunks within the same file.

## Parallel client

Missing chunks can be sent concurrently:

```text
worker 1 → chunk 23
worker 2 → chunk 24
worker 3 → chunk 25
worker 4 → chunk 26
```

Chunk completion order is irrelevant because the manifest index defines reconstruction order.

## Measured resume experiment

The repository includes a controlled **32 MiB** transfer using **1 MiB chunks**.

The connection is simulated as dropping after 23 of 32 chunks:

```text
File size                         32 MiB
Chunks                                32
Uploaded before disconnect            23
Chunks missing after reconnect          9

Naive restart traffic              32 MiB
DropShare resume traffic             9 MiB
Traffic avoided                     23 MiB
Restart traffic avoided             71.875%
```

The same run verified:

```text
Final SHA-256 matches source        yes
Second identical upload missing       0 chunks
Second identical upload traffic       0 bytes
Corrupted chunk rejected            yes
```

The exact result is committed in:

```text
experiments/resume_benchmark_summary.json
```

This experiment uses the real SQLite metadata and filesystem content store, but it calls the storage layer locally. It demonstrates **resume correctness and avoided retransmission**, not WAN throughput.

## Run the server

```bash
python -m pip install -e ".[dev]"

python scripts/run_api.py \
  --db data/dropshare.db \
  --storage data/storage \
  --port 8080
```

## Upload a file

```bash
python scripts/upload_file.py large-file.bin \
  --server http://127.0.0.1:8080 \
  --chunk-size 1048576 \
  --parallel 4
```

## Simulate an interruption

Send only the first few currently missing chunks:

```bash
python scripts/upload_file.py large-file.bin \
  --stop-after-chunks 20
```

The CLI prints the upload ID.

Resume later:

```bash
python scripts/upload_file.py large-file.bin \
  --resume-upload-id <upload-id>
```

The client asks the server which indices are still missing and transfers only those.

## API

### Start an upload

```text
POST /uploads
```

### Check resume state

```text
GET /uploads/{upload_id}
```

### Transfer a chunk

```text
PUT /uploads/{upload_id}/chunks/{chunk_index}
```

### Finish and verify

```text
POST /uploads/{upload_id}/complete
```

### Download by content hash

```text
GET /files/{file_sha256}
```

## Why this is more than multipart upload

The interesting part is not splitting a file.

The project makes these properties explicit:

```text
resume state
chunk integrity
whole-file integrity
parallel transfer
cross-upload deduplication
safe completion
```

That creates useful SDE questions:

- What state must survive a client disconnect?
- How does the server know a chunk is trustworthy?
- Why verify the entire reconstructed file if every chunk already has a hash?
- How can two uploads reuse identical content?
- What changes if chunks arrive out of order?
- Why does fixed-size chunking deduplicate poorly if bytes are inserted near the beginning?

## Repository layout

```text
.
├── configs/
├── docs/
│   ├── methodology.md
│   ├── protocol.md
│   └── limitations.md
├── experiments/
│   └── resume_benchmark_summary.json
├── scripts/
│   ├── run_api.py
│   ├── upload_file.py
│   └── run_resume_benchmark.py
├── src/dropshare/
│   ├── api.py
│   ├── client.py
│   ├── db.py
│   ├── hashing.py
│   └── storage.py
└── tests/
```

## Tests

```bash
pytest -q
```

The suite covers:

- chunk manifests;
- end-to-end assembly;
- corruption rejection;
- resume state;
- second-upload deduplication;
- repeated-chunk reuse;
- incomplete-completion rejection.

## Limitations

- single-node SQLite metadata;
- no chunk garbage collection;
- no authentication layer;
- fixed-size rather than content-defined chunking;
- local correctness benchmark rather than network performance benchmark.

See [`docs/limitations.md`](docs/limitations.md).
