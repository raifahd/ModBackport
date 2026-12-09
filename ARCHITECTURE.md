# ModBackport architecture

## Service layout

```text
ModBackport/
├── apps/web/            Next.js, React, TypeScript, Tailwind and shadcn/ui
├── services/api/        FastAPI, Pydantic, SQLAlchemy and Alembic
├── services/worker/     Celery inspection, Modrinth lookup and report generation
├── packages/contracts/  Shared report schema and generated OpenAPI client types
├── infra/compose/       Docker development topology and local S3-compatible storage
├── infra/forge/         Pinned target toolchain and trusted smoke fixture
├── docs/               Architecture decisions and technical references
├── README.md
├── ARCHITECTURE.md
├── DEVELOPMENT.md
├── SECURITY.md
└── PROJECT_STATUS.md
```

The public site explains scope and gives users access to their accounts. The signed-in dashboard supports choosing a JAR, identifying its Modrinth project, following processing progress and reading reports. Next.js proxies same-origin API requests. FastAPI owns account, session, upload and job access decisions. PostgreSQL holds account data, job state, report snapshots and structured job events. Redis carries Celery messages with job IDs. A storage adapter targets a private R2 bucket in hosted environments and a local S3-compatible bucket in development.

## Inspection flow

1. Authenticate the owner. Accept a bounded multipart JAR stream and an optional explicit Modrinth project ID or slug. Compute SHA-256 during intake, reserve a private object key and confirm the write before atomically publishing an inspection job and outbox row in PostgreSQL. Reconcile stale staged uploads.
2. An outbox dispatcher sends job IDs to Celery. A worker claims a job with a lease and a fenced attempt number. Duplicate deliveries cannot publish stale events or overwrite a newer report. Retry transient service failures and reclaim expired leases with a bounded retry budget.
3. Pass the archive as read-only input to a disposable, resource-limited parser sandbox. Read selected metadata and Java class headers without loading classes, extracting files or running uploaded code. Return bounded structured evidence. The worker orchestrator handles storage, queue and Modrinth access outside the parser sandbox.
4. Resolve the Modrinth identity. Use a user-supplied ID or slug and label it user-selected. Offer SHA-512 lookup as an explicit opt-in for private uploads. Only a hash match verifies the uploaded file's association with the project. If neither method identifies the project, record identity as unresolved.
5. Query the identified project's public versions using `loaders=["forge"]` and `game_versions=["1.17.1"]`. Validate returned loader and game version fields. Record the project ID, match method, lookup time and version IDs, URLs and release channels. Distinguish a stable release from beta and alpha builds. A result applies only to the identified Modrinth listing. An empty list, a failed request and an unresolved project have distinct outcomes. [Modrinth API overview](https://docs.modrinth.com/api/)
6. Write the report, terminal job state and final event together. The dashboard polls the owner's job and event endpoints. A successfully completed inspection may report incompatibilities or uncertainty.

Metadata evidence includes manifest fields, Forge mod IDs, declared versions, licence strings, loader and Minecraft ranges, declared dependencies and the highest observed Java class-file version. Detect Fabric and NeoForge markers and report conflicting markers as ambiguous. Evaluate numeric hard Maven ranges from required Minecraft and Forge dependencies in Forge `mods.toml`. Report unsupported declarations as unknown. Other dependency requirements remain evidence for separate review. Report Java class versions by archive location. Apply the Java 16 multi-release lookup rules per class path, count selected class files above Java 16's limit and include up to 20 example paths. [Java 16 JAR specification](https://docs.oracle.com/en/java/javase/16/docs/specs/jar/jar.html) Bound nested archive handling and disclose skipped coverage. A compatible declaration or an existing release does not establish that the uploaded JAR runs.

## Initial PostgreSQL schema

Use UUID primary keys, UTC timestamps, foreign keys and explicit status constraints. JSONB fields carry versioned schemas at the API boundary.

| Table | Main fields and constraints |
| --- | --- |
| `users` | `id`, unique normalized `email`, `password_hash`, `created_at` |
| `sessions` | `id`, `user_id` FK, unique `token_digest`, `created_at`, `expires_at`, `revoked_at` |
| `uploads` | `id`, `owner_id` FK, unique `object_key`, display filename, byte count, SHA-256, intake state, timestamps and expiry |
| `inspection_jobs` | `id`, `owner_id`, `upload_id`, fixed target, optional Modrinth project, hash-lookup consent, status, stage, attempt number, lease expiry, timestamps and public error code. Composite FK enforces shared upload ownership |
| `job_outbox` | `id`, `job_id` FK, dispatch attempts, next dispatch time and sent timestamp |
| `job_events` | `job_id` FK, per-job sequence, code, level, bounded sanitized message, timestamp. Composite primary key on job and sequence |
| `compatibility_reports` | `job_id` PK and FK, schema version, structured payload, created timestamp |

Index owner and creation time for dashboard pagination, pending dispatch time for outbox polling, and status and lease expiry for recovery. Share the job owner's authorization boundary with events and reports. UUIDs and hashes are identifiers, never access credentials.

## Initial API contract

| Endpoint | Response |
| --- | --- |
| `POST /v1/auth/register`, `POST /v1/auth/login` | Account summary and session cookie |
| `POST /v1/auth/logout`, `GET /v1/account` | Session revocation or current account |
| `GET /v1/modrinth/projects/{project}` | Public identified project and fixed-target availability, or a typed upstream error |
| `POST /v1/inspections` | Multipart JAR and optional lookup settings. Returns HTTP 202 with upload ID and job ID after durable intake |
| `GET /v1/inspections` | Cursor-paginated jobs for the authenticated owner |
| `GET /v1/inspections/{id}` | Job status, current stage, timestamps and public failure code where applicable |
| `GET /v1/inspections/{id}/events` | Owner-visible events with sequence cursor |
| `GET /v1/inspections/{id}/report` | Versioned report once available. HTTP 409 while pending or when a terminal failure produced no report |
| `DELETE /v1/uploads/{id}` | Owner-authorized deletion, returning HTTP 202 during cleanup |

Return typed errors with `code`, `message` and `request_id`. Return HTTP 404 for missing or foreign job and upload IDs. Expected intake responses include HTTP 413 for size limits, HTTP 415 for unsupported media, and HTTP 422 for invalid form fields.

Job states are `queued`, `running`, `retrying`, `completed` and `failed`, with terminal completion or failure backed by database writes. Terminal parser errors retain sanitized diagnostic events. A report contains `schema_version`, `target`, `input_evidence`, `official_release_lookup`, `metadata`, `findings`, `limitations` and `verification`. Each finding states its evidence and severity. Report statuses for the Modrinth lookup are `found`, `not_found_on_modrinth`, `identity_unknown` and `unavailable`. In milestone one the verification fields record `build: not_run` and `game_test: not_run`.

## Target toolchain and future backports

Use a verified 64-bit JDK 16, the Forge `1.17.1-37.1.1` recommended MDK, its Gradle 7.2 wrapper, a pinned ForgeGradle 5.1 patch and Mojang's official mappings for 1.17.1. Verify the wrapper and exact plugin patch against the MDK and build a trusted fixture in a separate toolchain image before recording the final lock and smoke result. [Forge 1.17.1 releases](https://files.minecraftforge.net/net/minecraftforge/forge/index_1.17.1.html), [Forge 1.17.x setup](https://docs.minecraftforge.net/en/1.17.x/gettingstarted/), [ForgeGradle 5 setup](https://docs.minecraftforge.net/en/fg-5.x/gettingstarted/), [Forge community MDK notes](https://forge.gemwire.uk/wiki/Getting_Started/1.17)

Later milestones use ASM for bytecode references and JavaParser for source, with an index of 1.17.1 Forge and Minecraft symbols and mappings. Experimental CFR or FernFlower output remains a separate, licence-gated input. Backports begin only after an official target-release check and source/licence review. AI-assisted changes require human review, compilation and applicable isolated game tests. Future conversion jobs retain logs, a structured compatibility report and explicit build and game-test outcomes. A proposed patch alone cannot produce a successful conversion status.

## Milestone one service wiring

The development stack uses a standalone PostgreSQL outbox dispatcher and a separate Celery process. Delivery includes the expected attempt number. The dispatcher recovers expired leases and republishes old, unclaimed dispatches. Upload deletion revokes access in PostgreSQL immediately. The dispatcher removes the private object and cascades job, report and event deletion. Structural archive validation happens in the sandbox after intake validates the JAR extension, ZIP signature and byte limit. Invalid ZIPs that reach a worker receive a terminal failure and a diagnostic event.

The JSON report types live in `packages/contracts/modcontracts/report.py`. The frontend consumes `apps/web/lib/generated.ts` and sends requests through a same-origin Next.js route handler that forwards a fixed set of API paths. See [Development](DEVELOPMENT.md) for OpenAPI export and regeneration.


## Source analysis

The standalone analyzer uses ASM to read type names, static members and instance members from the trusted Forge fixture’s compile classpath and JavaParser to find named type and selected member references in local Java folders or source ZIPs. ZIP entries are bounded and read in place. It uses Forge 37.1.1 with official 1.17.1 names and rejects input classpaths that lack the expected development archive or key target classes. The scanner returns JSON with file, line, column and symbol for each missing type. Instance checks cover typed parameters, local declarations, simple variable aliases, casts, and direct object construction. The target index follows parent classes and interfaces from the trusted Forge classpath and Java toolchain without adding third-party packages to source matching. The private dashboard accepts source ZIPs when the source parser is enabled. The API stores them in the same private bucket and queues the existing inspection job. The launcher runs a fixed source parser image with the trusted index baked in and passes only ZIP bytes over stdin. The worker stores a distinct source report, and source ZIPs can check Modrinth only with an explicit public project ID or slug. An opt-in Java compile check uses a separate fixed image with the Java 16 compiler and trusted development classpath and returns diagnostics in the source report. Installable mod builds and game tests remain separate. Full symbol resolution and dependency analysis are pending. [Source analyzer usage and limits](services/source-analysis/README.md)

## Candidate builds

The owner can request a build for the exact source ZIP they reviewed and confirm that they checked official releases and the required licence notices. The job ties this review to the owner, upload hash and intake time. If the owner supplies a Modrinth project, the worker checks it before building and stops if it finds a target version or cannot verify the lookup result. The dashboard asks the owner to check the publisher’s listings, which also covers projects without a Modrinth listing.

The dedicated launcher accepts a build mode and sends ZIP bytes to a fresh candidate image. Trusted preparation exports the Java 16 compiler inputs, official-to-runtime mappings and remapper used by the Forge 37.1.1 fixture. The sandbox stages only the supported Java and resource paths and licence notices, validates the Forge manifest and target ranges, compiles, packages and remaps the JAR. The report keeps the Java compile check, candidate build and game-test status separate.

The worker stores a bounded candidate in private object storage under a key derived from the upload ID. The attempt fence and upload lock protect publication. The report records the size and SHA-256. `GET /v1/inspections/{id}/candidate` checks owner and expiry and serves the verified bytes as an attachment. Deleting or expiring the upload revokes access and schedules cleanup of both objects.

After testing a downloaded candidate in Minecraft, the owner can save the result through `POST /v1/inspections/{id}/game-test`. The request includes the candidate SHA-256 and an outcome. The API checks ownership, expiry and the digest before updating the private report. It records the time of the owner's report and keeps the build outcome independent.

The local candidate command shares the launcher's build container and result format. It can produce a private JAR from a reviewed source ZIP without the web stack. It prints the JAR's SHA-256 for the later game test.

## Required mod release checks

New source reports keep the required Forge mod IDs and the ranges read from their manifests. `GET /v1/inspections/{id}/dependencies/{mod_id}?project={project}` checks a public Modrinth project chosen by the owner. It filters to Forge 1.17.1 and compares each listed version to every recorded numeric Maven range for that dependency. An excluded range takes precedence. Unsupported syntax and qualified version strings need manual review. The lookup compares listing text. The owner checks the downloaded JAR's mod ID, declared version, Forge requirements and licence before use.

The signed-in dashboard can open a Modrinth `.mrpack` and read its index in the browser. It sends batches of indexed mod file hashes to `POST /v1/modrinth/modpack-files`. The API uses Modrinth's bulk hash and version lookup endpoints with the fixed target filters. The report shows a listed target version, a recognized file with no target version listed, or an unidentified file. Pack overrides, dependency solving and assembly of a target pack still need review and implementation.

## Dashboard JAR source recovery

With `SOURCE_RECOVERY_ENABLED=true`, the owner can choose **Start backport** when uploading a mod JAR. The request records that the owner chose recovery for that upload. The worker inspects the JAR and checks for a target release if a Modrinth project is supplied or identified through an opted-in hash lookup. Recovery runs on a separate launcher socket so a large JAR can be recovered while the inspection socket stays available.

The worker publishes the source review ZIP through the same attempt fence and private storage rules as candidate builds. `GET /v1/inspections/{id}/recovered-source` serves the ZIP after verifying ownership, expiry and the stored SHA-256. The report shows the recovered source or the reason recovery stopped. Build and game-test states are separate.

With source analysis enabled, `POST /v1/inspections/{id}/recovered-source/analysis` verifies the recovered ZIP and queues it as a new private source inspection. It carries forward the selected public project and has its own retention and deletion controls. The job runs static source analysis.

The owner can download the analyzed ZIP through `GET /v1/inspections/{id}/source`. After review, `POST /v1/inspections/{id}/source/build` checks the reviewed digest and queues a candidate job from those same verified bytes. The new build inspection has independent retention and uses the existing release check and isolated compiler. Manual edits can be submitted through the source ZIP upload.

An owner can authorize the supported rewrites from a completed source report. `POST /v1/inspections/{id}/source/adapt` queues a private adaptation inspection tied to the original ZIP digest. The source parser runs the allowlisted rewrites in a disposable container. It returns the changed paths and lines and, when changes apply, a separate review ZIP. The report links to `GET /v1/inspections/{id}/source/adapted`. The candidate request from that report uses the adapted ZIP's digest and runs the existing source and build checks on the adapted bytes.

**Start backport** submits `automatic_backport=true` when source recovery, analysis and builds are enabled. The JAR job checks the target release, recovers source, applies supported rewrites and tries the isolated build using the resulting bytes. It stores the available source ZIPs and candidate on the original inspection and records each outcome. The existing reviewed source workflow is also available from the recovered ZIP.

After the owner marks a candidate as passed in Minecraft, a new automatic backport can reuse it for the same account and exact original SHA-256. The worker verifies the saved artifact size and SHA-256 and publishes a private copy under the new upload. Expired or deleted uploads are excluded. An operator can attach a privately assisted candidate already tested by the owner to its original inspection with `python -m processor.tested_candidates`. The command requires both digests, checks the Forge metadata and mod IDs, and reads the candidate JAR from standard input.
