# Releasing RAG Preflight

Only `rag-preflight/` is published to PyPI. The Chroma, FAISS and shared reference
packages remain source examples in this repository.

## One-time repository setup

1. Make the GitHub repository publicly readable before publishing so the package
   metadata and documentation links do not return 404.
2. Revoke any OpenAI key that has been pasted into a chat, terminal transcript or
   other external system. Never store a replacement key in this repository.
3. In GitHub, create environments named `testpypi` and `pypi`. Configure a required
   reviewer on `pypi` so production publication needs explicit approval.
4. Before merging the rename, register the pending Trusted Publisher on
   production PyPI to check that it accepts `rag-ingestion-preflight`. Then
   register the same distribution on TestPyPI using its own environment.
   No long-lived repository token is required.

Repository visibility, provider-key revocation, PyPI account configuration and
GitHub environment reviewers are account-side actions and cannot be established
by a source commit.

## Release procedure

1. Confirm `main` is clean and current CI is green.
2. Confirm both indexes have a Trusted Publisher for `rag-ingestion-preflight`.
   The previous TestPyPI publisher for `rag-preflight` does not carry over.
   Use owner `ShyamSundar29`, repository `rag-preflight`, workflow `release.yml`,
   and environment `testpypi` or `pypi` for the corresponding index.
3. Run all library and reference-application tests and type checks.
4. Build into a temporary directory and run `twine check --strict` on the wheel
   and source distribution.
5. After review, replace the old staging-only `v0.1.0` tag with an annotated
   tag on the approved commit. The old tag builds the former distribution name.
   The release workflow builds once, publishes the artifacts to TestPyPI,
   checks installation and CLI behavior, and then waits
   at the protected `pypi` environment before publishing the same artifact to PyPI.
6. Approve the `pypi` job only after checking the TestPyPI project page and smoke
   results. Cancel it if the metadata, README or installation is wrong.
7. Install `rag-ingestion-preflight==0.1.0` from PyPI in a clean environment
   and run the CLI smoke test again.
8. Create the GitHub release from the annotated tag and attach the checked wheel,
   source distribution and SHA-256 checksums.

PyPI versions are release artifacts. Fix a failed candidate before approving the
production environment. If a smoke check fails for a transient reason and the
TestPyPI artifacts are correct, rerun the failed check. If a fix requires
rebuilding and uploading files whose names have already been used on TestPyPI,
use a new version.
