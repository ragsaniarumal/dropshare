# Limitations

- SQLite keeps the reference implementation single-node.
- The benchmark calls the storage layer locally and does not claim WAN throughput.
- Authentication, authorization and encrypted transport termination are outside the repository's focus.
- There is no garbage collector for chunks that are no longer referenced.
- Client-side manifest computation requires reading the full file once before upload.
- Fixed-size chunking does not deduplicate shifted content as effectively as content-defined chunking.
- Cross-user deduplication can create information side channels in real multi-tenant systems and would require a deliberate security policy.
- The client stores the resume upload ID externally; a production client would persist session metadata automatically.
- Per-chunk parallelism is thread-based and intentionally simple.
