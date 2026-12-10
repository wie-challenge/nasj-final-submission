# AI-P6 Independent AI Backend CI/CD

## Scope & Independence
The Python AI backend (`wie-challenge/ai-backend`) is built, tested, packaged, and deployed independently from `wie-challenge/website`. Website updates do not require AI backend rebuilds, and AI backend updates do not trigger website deployments.

## Release integrity

GitHub reports `wie-challenge/ai-backend` as a private repository. GitHub supports private artifact attestations on Enterprise Cloud using its private Sigstore instance. This workflow does not publish attestations. The release procedure uses the authenticated GitHub Actions run and explicit SHA-256 authorization:

1. Check the successful hosted run, its source revision, and the artifact's run identity in GitHub. Download the artifact from that run and verify the bundle checksum before using it to create the target host authorization.
2. Authorize the exact bundle digest at `/etc/nasj-ai/releases/<sha>` using a root-owned mode `0600` file containing `sha256:<digest>`.
3. Deliver through the dedicated restricted SSH entrypoint `/usr/local/libexec/nasj-ai-ssh-command` with `deploy-ai <sha40> sha256:<hex64>`. The deploy helper checks the bundle digest, protocol `nasouj.chat.v1`, and storage before changing the worker.
4. The helper restores the previous immutable release if the worker fails startup or the health check.

## Production Activation Gate
Automatic production deployment from CI is **disabled**. Production installation and activation require explicit operator authorization.
