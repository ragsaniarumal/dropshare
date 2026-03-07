# Methodology

## Core question

How can a large upload recover from an interrupted connection without retransmitting bytes the server already verified?

DropShare separates a file into fixed-size chunks and treats each chunk as independently verifiable content.

## Manifest

Before transfer, the client computes:

```text
filename
file size
full-file SHA-256
chunk size
ordered chunk SHA-256 values
ordered chunk sizes
```

The full-file hash identifies the final content. Chunk hashes identify reusable transfer units.

## Start / resume protocol

The client sends the manifest first:

```text
client manifest
      ↓
server checks content-addressed chunk store
      ↓
server returns missing chunk indices
```

Only missing indices are transmitted.

After a disconnect, the client requests upload status again and resumes from that set rather than restarting at byte zero.

## Content-addressed chunks

A chunk is stored under its SHA-256:

```text
chunks/<prefix>/<sha256>
```

Metadata is recorded once in SQLite.

If another upload references a hash already present on disk, the manifest entry is immediately marked received.

This enables:

- interrupted-session resume
- repeated-chunk reuse inside one file
- cross-upload deduplication

## Chunk integrity

For every uploaded chunk the server verifies both:

```text
actual byte length == declared chunk size
SHA256(actual bytes) == manifest chunk SHA256
```

The chunk is rejected before it can satisfy the upload manifest if either check fails.

## Atomic chunk write

New content is first written to a temporary file in the destination directory, flushed and fsynced, then atomically moved into the content-addressed path.

The metadata row is recorded after durable chunk content exists.

## Completion

Completion is allowed only when no manifest indices are missing.

Chunks are assembled in index order:

```text
chunk 0
chunk 1
chunk 2
...
    ↓
assembled file
    ↓
full-file SHA-256 verification
```

The final file is accepted only if its SHA-256 equals the original manifest hash.

This catches ordering problems or corrupted storage even after every individual chunk has been received.

## Parallel transfer

The HTTP client uploads missing chunk indices with a bounded thread pool.

Chunks are independent, so completion order does not matter. The manifest's integer index determines assembly order.

## Controlled resume experiment

The committed benchmark uses a 32 MiB file split into 32 chunks of 1 MiB.

The first phase uploads 23 chunks and then simulates a disconnect.

Resume asks the store which chunks remain and sends only 9.

The comparison is:

```text
naive restart after disconnect:
32 MiB transmitted again

resumable transfer:
9 MiB transmitted after reconnect
```

So 23 MiB, or 71.875% of restart traffic, is avoided in that specific controlled scenario.

The benchmark also verifies:

- final reconstructed SHA-256 equals the source;
- a second identical upload requires zero chunk bytes;
- a deliberately corrupted chunk is rejected.

The experiment exercises the real SQLite metadata and filesystem storage layer directly. It is a correctness/traffic-savings benchmark, not an internet throughput benchmark.
