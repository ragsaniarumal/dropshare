# Transfer Protocol

## 1. Compute manifest

For a file split into chunk size `C`:

```text
H_file = SHA256(all file bytes)

H_0 = SHA256(chunk 0)
H_1 = SHA256(chunk 1)
...
```

## 2. Begin upload

```text
POST /uploads
```

The request contains the complete ordered manifest.

The response includes:

```text
upload id
received chunk indices
missing chunk indices
```

## 3. Upload only missing chunks

```text
PUT /uploads/{upload_id}/chunks/{index}
```

The raw request body is the chunk.

The server already knows the expected size and SHA-256 from the manifest.

## 4. Recover from interruption

The client persists the upload ID.

After reconnecting:

```text
GET /uploads/{upload_id}
```

and sends only `missing_chunks`.

The CLI supports this explicitly:

```text
--resume-upload-id <id>
```

## 5. Complete

```text
POST /uploads/{upload_id}/complete
```

Completion fails while any chunk is missing.

The server assembles the file and verifies its full SHA-256.

## 6. Download

Completed content is addressable by its content hash:

```text
GET /files/{file_sha256}
```

## Failure cases

### Corrupted chunk

Rejected with a checksum mismatch. It remains missing.

### Wrong chunk length

Rejected before storage.

### Client disconnect

Already verified chunks remain stored. Resume queries the missing set.

### Duplicate content

If the same SHA-256 chunk is already stored, no transfer is required for that manifest entry.

### Incomplete completion request

Rejected until all chunk indices are available.

### Final assembly mismatch

The file is not marked complete.
