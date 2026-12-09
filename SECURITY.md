# Security and privacy

## Accounts and access

Use Argon2id password hashing and rotating, opaque sessions. Store only a digest of each random session token. Send the token in an HttpOnly cookie with Secure enabled in production and a restrictive SameSite setting. Verify the configured request origin on state-changing browser requests. Apply generic authentication errors and rate limits to login, registration, lookup and upload operations. Use same-origin routing and enforce ownership in the API for each upload, job, event and report.

## Untrusted archives

The API streams upload bytes and never runs user input. The inspection sandbox receives one object as read-only input and has no network, secrets, Docker socket or host mounts. Run as a non-root user with dropped capabilities, a read-only root filesystem and bounded CPU, memory, process count, temporary storage and wall-clock time. A narrowly scoped launcher controls the disposable job sandbox, separate from the public API and Celery task credentials. The production launcher must pass a deployment test for these controls before public uploads are enabled.

Read only bounded archive entries in place. Reject malformed and encrypted archives, unsafe paths, ambiguous duplicate entries and inputs that exceed configured size, compression-ratio, metadata or entry-count limits. Sanitize metadata for display and cap worker output. Uploaded classes, scripts and Gradle plugins are never loaded by the inspection workflow.

Future builds and game tests use a separate disposable execution pool under equivalent controls. A trusted dependency preparation step verifies and stages permitted dependencies. Untrusted execution receives no network or reusable writeable caches.

## Storage, licences and outbound requests

Keep uploads and reports private by default. Use server-generated object keys, separate scoped storage credentials, TLS and documented retention. Delete or expire objects and clean up incomplete writes, and prevent deletion races from publishing new results after access has been revoked. Owner-visible events contain bounded, sanitized details. Application logs exclude session tokens, signed URLs and uploaded code.

Query only the configured Modrinth endpoint. Never dereference arbitrary URLs supplied by users or found in archived metadata. Disclose the outbound project identifier or opted-in SHA-512 lookup. Send neither the JAR contents nor private metadata to Modrinth. Use licence fields as evidence and require a separate rights check before generating or distributing a patch, build artefact or decompiled output. Store private input outside public search indexes.

## Development launcher

Compose starts a dedicated local launcher that has Docker control and no network connection. The API and Celery orchestrator receive no Docker socket. Only the worker mounts the private launcher Unix socket, and the launcher accepts a single bounded archive byte stream with no caller-controlled paths, image names or commands. It starts a fresh parser container without credentials, mounts or writable storage. It bounds its input, output and time, and removes children on completion or launcher restart.

The launcher is a trusted Docker control-plane component. For a hosted deployment, operate it against a dedicated worker daemon that has no unrelated workloads and verify the parser container's isolation before accepting public uploads. The development MinIO credential has local administrative privileges. Configure scoped credentials for hosted storage. The API groups IP-based limits by the connected peer. Behind the development proxy this is an aggregate limit, and login and upload also have per-account limits. An internet deployment needs a rate-limiting ingress with trusted client addressing.

The worker skips nested JAR contents. Startup and integration claims require a Compose run with a reachable Docker daemon. [Project status](PROJECT_STATUS.md)


## Local source analysis

The command-line scanner reads an authorized local source directory or ZIP. It never invokes build files or follows symbolic links from a directory. ZIP entries are read in place with size, count, and compression limits. Unsafe paths and duplicate names are rejected. The scanner performs no extraction. It caps Java file count, size, and report output. Generate the index from the trusted Forge fixture’s classpath. If source uploads are enabled, only the dedicated launcher can start the fixed source parser image. It creates a disposable container without network access, secrets, host mounts or Docker access. Its root filesystem and baked-in target index are read-only. A size-limited temporary filesystem holds the ZIP for the scan. Source ZIPs and reports use the same account access, deletion and expiry controls as JAR inspections.


An optional source compile check uses a separate disposable image with the fixed Java 16 compiler and trusted Forge classpath. The launcher passes the same bounded ZIP protocol. The compiler reads Java source in place, disables annotation processing, discards generated classes, and has no network, host mounts, or uploaded build scripts. Only an explicitly supplied public project ID or slug can be sent to Modrinth for a source report.

The local source adaptation command requires authorization and writes a new review ZIP from a bounded input. It parses source without loading classes or running build scripts. Review and build permissions apply to the revised ZIP.

Dashboard adaptation requires the authenticated owner's request, a valid origin and the original source digest. The worker runs the fixed Java parser in a disposable network-isolated container and publishes the revised ZIP under the same attempt and expiry checks as build artifacts. A candidate for the adapted source requires a new review of that exact ZIP. Deleting or expiring the adaptation inspection revokes access to its adapted ZIP and schedules object cleanup.

## Candidate build isolation

Candidate builds are off by default. The trusted preparation image is the only build step that uses dependency repositories. Each reviewed ZIP is processed by a fresh networkless container with a non-root user, a read-only root, dropped capabilities, no host mounts or credentials, and limits on CPU, memory, processes, temporary storage, time and output. The build image has only the Java toolchain, staged dependencies, remapper and fixed builder. It does not invoke Gradle, uploaded scripts or annotation processors. Custom build hooks and bundled classes and JARs are blocked. The builder does not run the resulting mod.

The owner’s review applies to the exact ZIP digest stored with the upload. The dashboard asks the owner to review the source, licence notices and publisher releases before requesting a candidate. The API checks the same ownership, retention and deletion rules as it does for the source report. Downloads are attachments with no public or signed links. A hosted rollout still requires the dedicated daemon and deployment isolation checks.

The local candidate command uses the same offline build container. It requires an explicit review confirmation and writes the candidate to a new owner-only file.

Only the signed-in owner can record a game-test result for a completed candidate. The update requires the configured origin and the candidate's SHA-256. The report and checklist identify the result as owner-reported. The normal upload expiry and deletion rules apply.

Automatic backports use the same isolated recovery, adaptation and build stages. Reusing a tested candidate requires an active private inspection from the same account and a matching original SHA-256. The worker verifies the candidate's recorded digest and size before copying it to the new upload. Uploaded classes are not executed by this workflow.

Only the source report owner can check a dependency recorded on that report. Modrinth receives the selected public project identifier and the fixed target filters. The private dependency ID, ranges and source contents stay within ModBackport. The check returns release links without retrieving or installing dependency JARs.

The pack checker reads only the bounded Modrinth index in the user's browser. Choosing to check releases sends SHA-512 hashes to the API and Modrinth. Pack names, paths, files and manifest download URLs stay in the browser. The API checks the session and request origin, rate-limits the account and bounds each request and upstream response.

## Local source recovery

An explicit author or licence approval is required before running the local recovery command. The trusted image pins the decompiler by SHA-256. A disposable networkless container checks the input archive, stages class files for the decompiler and returns a bounded ZIP of Java, selected review metadata and files from the `assets/` and `data/` trees. Those resource trees exclude nested JARs, ZIPs and classes. Uploaded classes are data for the decompiler. The host command creates a private file and refuses to overwrite an existing output. The local private workspace is excluded from Git and Docker build contexts.

The optional dashboard recovery flow uses the same networkless recovery image as the local command. The authenticated owner requests recovery by choosing **Start backport** for the submitted JAR. When a Modrinth check runs, its result controls whether recovery proceeds. The worker stages the review ZIP in private storage. Owner access, deletion, expiry and download integrity checks apply to the ZIP.

Starting analysis from a recovery report requires the same owner, a valid origin and the normal upload rate limit. The API checks the recovered ZIP's size and digest before storing it through private upload intake. The source inspection has its own expiry, and the owner can delete it from its report.

A build requested from a completed source report requires the same owner, a valid origin, explicit review confirmation, and the exact SHA-256 from the report. The API verifies the source object before creating a separate private build inspection. The source upload must still belong to the owner and remain active when the build inspection is queued.
