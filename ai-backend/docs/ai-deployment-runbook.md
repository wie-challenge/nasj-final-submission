# NASJ AI Backend Automatic CI/CD Runbook

## 1. How Automatic AI Deployment Works

1. A push or PR merge to `wie-challenge/ai-backend` `main` triggers `.github/workflows/ci.yml`.
2. The `check` job runs on Python `3.12` and `3.14` (`ruff check`, `ruff format --check`, `mypy`, `pytest`, `check_content.py`, `bash -n`, `test_nasj_ai_deploy.py`, `pip-audit`, `uv build`, isolated wheel import check) and uploads `nasj-ai-release` (`nasj-ai-release-<sha>.tar.gz` + `.sha256`).
3. When `github.event_name == 'push' && github.ref == 'refs/heads/main' && vars.AI_DEPLOY_ENABLED == 'true'`, the `deploy` job downloads `nasj-ai-release`, verifies `.sha256`, builds a canonical JSON assertion binding `repository`, `workflow`, `ref`, `sha`, `run_id`, `run_attempt`, `artifact_id`, `artifact_digest`, `bundle_sha256`, and `protocol: nasouj.chat.v1`, signs it with the Ed25519 `AI_RELEASE_SIGNING_KEY` secret, and streams `[b64(assertion)\nb64(sig)\n + release.tar.gz]` over restricted SSH (`nasj-ai@$AI_DEPLOY_HOST`) to `deploy-ai <sha> sha256:<digest> --attested`.
4. On `<VPS_IP>`, `/usr/local/libexec/nasj-ai-ssh-command` invokes `sudo -n /usr/local/sbin/nasj-ai-deploy` under `/var/lib/nasj-ai-deploy/deploy.lock` (coordinating with `/var/lib/nasj-deploy/deploy.lock`), verifies `/etc/nasj-ai/enable-attested`, verifies the Ed25519 signature against `/etc/nasj-ai/release-signing.pub`, records a durable replay claim in `/var/lib/nasj-ai-deploy/provenance-claims/<sha>/digest`, installs the venv, atomically updates `/srv/nasj-ai/current`, restarts `nasj-ai-worker.service`, and verifies worker import health.

## 2. Trust Model

- **Not Sigstore/OIDC:** `wie-challenge/ai-backend` is a private repository without GitHub native artifact attestations. Instead, it uses **workflow-bound Ed25519 CI release signing + SHA-256 bundle binding**.
- `AI_RELEASE_SIGNING_KEY` exists only in GitHub Actions Secrets; the VPS holds only the public key `/etc/nasj-ai/release-signing.pub` (`0644 root:root`). The `nasj-ai` SSH key cannot forge a valid release assertion.

## 3. Required GitHub Secrets & Variables (`wie-challenge/ai-backend`)

- Variable: `AI_DEPLOY_ENABLED` (`true` to arm, `false` to disarm)
- Secrets: `AI_DEPLOY_HOST`, `AI_DEPLOY_HOST_KEY`, `AI_DEPLOY_SSH_KEY`, `AI_RELEASE_SIGNING_KEY`

## 4. Operations, Rollback, Disarming & Coordination

- **Disable automatic AI CD:** Set `AI_DEPLOY_ENABLED=false` in GitHub repository variables and/or `sudo rm -f /etc/nasj-ai/enable-attested` on the VPS.
- **Inspect worker & RabbitMQ health:**
  ```bash
  sudo systemctl status nasj-ai-worker.service rabbitmq-server.service nasj-ai-monitor.timer
  sudo /usr/local/libexec/nasj-ai-monitor
  sudo RABBITMQ_NODENAME=rabbit@localhost rabbitmqctl list_queues -p nasj-website name messages consumers
  ```
- **Supported rollback:** Switch `/srv/nasj-ai/current` back to `/srv/nasj-ai-releases/<previous_sha>` under `/var/lib/nasj-ai-deploy/deploy.lock` and `sudo systemctl restart nasj-ai-worker.service`. Never delete `/var/lib/nasj-ai-deploy/provenance-claims/<sha>`.
- **Failed deployment recovery:** Inspect `/var/lib/nasj-ai-deploy/pending` and `/var/lib/nasj-ai-deploy/history/`, verify `nasj-ai-worker.service` is running on the previous healthy release, then remove `/var/lib/nasj-ai-deploy/pending` under the lock.
- **Website & AI coordination:** `nasj-ai-deploy` acquires `/var/lib/nasj-deploy/deploy.lock` (read-locked) before building/restarting so website and AI deployments never contend on CPU/RAM.
- **Credential rotation:** Rotate `AI_DEPLOY_SSH_KEY` (update `/home/nasj-ai/.ssh/authorized_keys` + GitHub secret) and `AI_RELEASE_SIGNING_KEY` (update `/etc/nasj-ai/release-signing.pub` + GitHub secret) independently of website credentials.
