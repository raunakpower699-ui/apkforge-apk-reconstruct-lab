# API reference

Base path: `/api/v1`. Interactive schema at `/docs`.

All errors share one shape, so a client can branch on `error.code` and still show
`error.message` to a person:

```json
{ "error": { "code": "UPLOAD_PART_CHECKSUM_MISMATCH", "message": "Chunk data does not match the supplied chunk SHA-256.", "details": { "computed": "…", "expected": "…" } } }
```

## Authentication

Bearer access token (JWT, HS256, 60 min default) plus a rotating refresh token.
Refresh tokens are stored as SHA-256 hashes and are single-use.

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/auth/register` | 201 + token pair. `ALLOW_REGISTRATION=false` → 403. |
| POST | `/auth/login` | 200 + token pair. |
| POST | `/auth/refresh` | Rotates: the old token is revoked. Replay → 401. |
| POST | `/auth/logout` | Revokes one refresh token. |
| GET | `/auth/me` | Profile, quota and usage. |

## Uploads

Chunked and resumable. Nothing is buffered: a part is streamed to disk while its
SHA-256 is computed.

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/uploads` | `{filename, size, mime_type, sha256?, chunk_size?}`. Size over the limit → 413. Over quota → 409. |
| GET | `/uploads?unfinished=true` | Resume list for the client. |
| GET | `/uploads/{id}` | Adds `received_part_numbers`, `missing_part_numbers`, `percent_complete`. |
| POST | `/uploads/{id}/parts` | multipart: `part_number`, `sha256`, `data`. Idempotent for an identical chunk. Bad checksum → 422. Oversized chunk → 413. |
| POST | `/uploads/{id}/complete` | `{sha256?, create_job}`. Assembles, verifies, and queues a job. Missing parts → 409 `UPLOAD_INCOMPLETE`. Whole-file mismatch → 409 `UPLOAD_FINAL_CHECKSUM_MISMATCH` and the upload is marked FAILED. |
| DELETE | `/uploads/{id}` | Removes the row and its stored chunks. |

Part geometry: part `n` covers bytes `[(n-1)*chunk, min(n*chunk, size))`. The server
rejects a part whose length differs from that range, so a truncated chunk can never
be silently accepted.

## Jobs

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/jobs` | `{upload_id}` for an already completed upload. |
| GET | `/jobs?status=&limit=&offset=` | Newest first. |
| GET | `/jobs/{id}` | Full job record. |
| GET | `/jobs/{id}/status` | Cheap poll target: status, stage, index, progress, `progress_determinate`, `queue_position`. |
| GET | `/jobs/{id}/logs?after_seq=` | Incremental log tail. |
| GET | `/jobs/{id}/summary` | Numbers for the result screen. |
| GET | `/jobs/{id}/report` | `reconstruction-report.json` as stored. |
| GET | `/jobs/{id}/tree?path=` | Directory listing read from the generated ZIP. |
| POST | `/jobs/{id}/retry` | Only FAILED / CANCELLED / PARTIAL. |
| DELETE | `/jobs/{id}` | Removes the ZIP, the report and the job directory. |
| GET | `/jobs/{id}/download` | ZIP with `Accept-Ranges: bytes`. |

Status values: `UPLOADED`, `QUEUED`, `ANALYZING`, `EXTRACTING`, `DECOMPILING`,
`RECONSTRUCTING`, `PACKAGING`, `VALIDATING`, `COMPLETED`, `PARTIAL`, `FAILED`,
`CANCELLED`.

## Download

```
GET /api/v1/jobs/{id}/download
Range: bytes=5242880000-
→ 206 Partial Content
  Content-Range: bytes 5242880000-9876543210/9876543211
  Accept-Ranges: bytes
  X-Content-SHA256: <zip sha256>
  ETag: "<zip sha256>"
```

- `200` for a full body, `206` for a range, `416` with `Content-Range: bytes */<size>`
  when the range is unsatisfiable.
- `X-Content-SHA256` lets the client verify what it wrote to disk.
- Each served range is recorded in the `downloads` table.

## System

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/health` | DB probe, free storage, worker stats, toolchain. |
| GET | `/system/status` | What the Home screen shows: backend, storage, queue, limits. Never faked. |

## Error codes

`INVALID_CREDENTIALS`, `EMAIL_ALREADY_REGISTERED`, `REGISTRATION_DISABLED`,
`TOKEN_EXPIRED`, `TOKEN_INVALID`, `REFRESH_TOKEN_REVOKED`, `ACCOUNT_DISABLED`,
`NOT_AUTHENTICATED`, `FORBIDDEN`, `UPLOAD_NOT_FOUND`, `UPLOAD_ALREADY_COMPLETED`,
`UPLOAD_TOO_LARGE`, `UPLOAD_INVALID_PART_NUMBER`, `UPLOAD_PART_TOO_LARGE`,
`UPLOAD_PART_SIZE_MISMATCH`, `UPLOAD_CHECKSUM_MISMATCH`,
`UPLOAD_PART_CHECKSUM_MISMATCH`, `UPLOAD_INCOMPLETE`,
`UPLOAD_FINAL_CHECKSUM_MISMATCH`, `UPLOAD_QUOTA_EXCEEDED`, `JOB_NOT_FOUND`,
`JOB_NOT_COMPLETED`, `JOB_NOT_FAILED`, `JOB_ALREADY_RUNNING`, `JOB_RUNTIME_EXCEEDED`,
`JOB_CANCELLED`, `INVALID_APK`, `CORRUPTED_ZIP`, `ZIP_ESCAPE_ATTEMPT`,
`APK_TOO_LARGE`, `INSUFFICIENT_STORAGE`, `MANIFEST_MISSING`, `MANIFEST_UNPARSEABLE`,
`RESOURCES_UNPARSEABLE`, `DEX_UNPARSEABLE`, `TOOL_MISSING`, `DECOMPILER_FAILED`,
`PACKAGING_FAILED`, `WORKER_CRASH`, `DATABASE_FAILURE`, `DISK_FULL`,
`INTERNAL_ERROR`.
