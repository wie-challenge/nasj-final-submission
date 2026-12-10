# Artifact-backed wellness qualification storage

## Candidate

Use a **private GitHub Release in `wie-challenge/ai-backend`** for the existing qualification bundle. The bundle remains local at `~/.local/share/nasj/wellness-qualification/wellness-qualification-2026-12-07.tar.gz` with SHA-256 `a5c203c91e67a930139b12c971ce17ca67a20121368c3411c6e5e501d114e3ad`. The bundle was locally verified and retained; it has not been uploaded.

The release workflow now accepts an exact release tag, asset name, and independently trusted SHA-256. It reads release metadata with the workflow's `GITHUB_TOKEN`, requires a published, non-prerelease, immutable release, verifies the asset digest when GitHub supplies one, enforces a 1 GiB maximum, downloads the asset through the authenticated Release Asset API over HTTPS, checks the downloaded byte count and SHA-256 before extraction, passes `--expected-sha256` to the bounded safe extractor, and emits JSON plus JUnit qualification evidence. Explicit dispatch with incomplete or invalid evidence fails closed. The bundle's current size is about 346 MiB, within this workflow limit.

The shared job token is scoped to `contents: read`. This supports private repository release asset download with a fine-grained token or the workflow token. No arbitrary URL input remains. The normal push/PR CI job is unchanged, and the deploy job still requires a push to `main` plus `AI_DEPLOY_ENABLED=true`.

## Owner configuration required

The repository currently has no Releases and immutable releases are disabled. A repository administrator must:

1. Open **Settings → General → Releases** for `wie-challenge/ai-backend` and enable **Immutable releases**, or use the repository immutable-releases setting endpoint documented by GitHub.
2. Confirm the proposed bundle contents are redistributable. The retained bundle reports two embedded model manifests without a declared license: `models/artifacts/wellness/activity/selected/v0.2.0/manifest.json` and `models/artifacts/wellness/anomaly/comparison/v0.1.0/manifest.json`. Do not publish this bundle until provenance is recorded or those files are excluded in a separately versioned, requalified bundle.
3. After licensing is clear, create a versioned release such as `wellness-qualification-2026-12-07`, upload the bundle as `wellness-qualification-2026-12-07.tar.gz`, publish the release, and verify GitHub reports `immutable: true` and an asset digest.
4. Start **Actions → AI backend checks → Run workflow** on the candidate branch. Enter the immutable tag, exact asset filename, and the trusted SHA-256 above. The workflow's repository token uses only `contents: read`; no PAT or external paid storage is needed.

Private GitHub Releases support authenticated asset downloads; the asset REST API documents `Contents: read` for fine-grained tokens and an octet-stream download. GitHub documents a 2 GiB per-file release-asset limit, so the retained bundle fits. Immutable releases protect published tags and assets from post-publication modification. This establishes version integrity; it should not be treated as a separate backup or a documented long-term retention guarantee. See [GitHub release limits](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases), [release asset API](https://docs.github.com/en/rest/releases/assets?apiVersion=2026-03-10), [release immutability](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases), and the [repository immutable-releases setting](https://docs.github.com/en/rest/repos/repos?apiVersion=2026-03-10#get-a-repositorys-immutable-releases-setting).

## Current gate

`M02 = PARTIAL / BLOCKED_EXTERNAL` for hosting, not for implementation. The local bundle is retained and its safe retrieval/verification workflow is implemented. Upload and immutable-release setting changes require the repository owner's licensing and configuration steps above. No upload, release, paid service, or owner setting was changed during this work.
