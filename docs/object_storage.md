# Object Storage: Versioning, Lifecycle and Restore Semantics

Applies to the four attachment categories of the member space platform:
member avatars (`avatar`), company document attachments (`attachment`),
event posters (`poster`) and knowledge base files (`knowledge`).

## Versioning

Every `put` creates a new immutable version (`version_id`). `delete` adds a
delete marker and never destroys prior versions — an accidentally deleted
object is recoverable by re-publishing its latest prior version.

## Lifecycle rule

Versions older than the retention window (`LIFECYCLE_RETENTION_DAYS`,
default 30 days) are no longer eligible for restore. This implements the
"mis-deleted files recoverable within 30 days" requirement: restore succeeds
on day 29 and correctly fails outside the window (verified by
`tests/test_storage.py::test_out_of_lifecycle_restore_fails`).

Version expiry itself is executed by the storage tier's lifecycle rule: in
production the S3-compatible bucket runs a 30-day noncurrent-version
expiration rule; the local drill store keeps every version on disk and
restricts restore eligibility by the same window, so the drill reproduces
the production recovery semantics without deleting anything behind the
operator's back.

## Production integration point

The drill uses `LocalVersionedStore` so the exercise runs without cloud
credentials. For the production private deployment, implement the
`StorageBackend` protocol against the client's S3-compatible endpoint:

- endpoint / credentials: `OBJECT_STORE_ENDPOINT`, `OBJECT_STORE_ACCESS_KEY`,
  `OBJECT_STORE_SECRET_KEY` (environment only, never in code)
- enable bucket versioning + the 30-day lifecycle rule on the bucket
- map `delete` to an S3 delete marker; restore = copy prior version to a new
  live version

`S3VersionedBackend` in `app/storage.py` is the wiring stub.
