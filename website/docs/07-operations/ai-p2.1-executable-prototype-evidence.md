# AI-P2.1 executable deployment prototype evidence

Status: **prototype review gate only**. These results do not qualify AI-P2, authorize
production deployment, or replace the required 20 matched trials.

## Tested artifacts and guest

- Branch: `feat/nasj-deployment-availability`.
- Active release: `65ef68340f26f9c90af5f90cefdfe28a92f75751`.
- Candidate release: `ce26278c4311d26479b75e8df710ee36d2f3762b`.
- Candidate D5 artifact: run `45794434464`, attempt `1`, artifact `15104948567`;
  release digest `sha256:9d9e8d1322b848daaebff22194865d30c97284337fee8b4cb909b1bf943d32fe`.
- Guest: QEMU/KVM, 2 vCPU, configured `-m 3936`, Ubuntu 24.04, actual packaged NASJ API
  and web releases, PostgreSQL 16, isolated disposable database, and D5 backup disk overlay.
- AI and RabbitMQ load were off. These are website deployment results only.

The candidate ZIP and D5 provenance were independently verified before the controller
accepted the candidate. The prototype checked the root-owned receipt, artifact digest,
one-time claim, D5 pending marker, immutable release directory, schema compatibility,
explicit migration approval, and backup hook. Production deployment helpers and website
automatic CD were not changed.

## Successful cutover and rollback

The measured successful deployment used:

```sh
sudo /usr/local/bin/measure-blue-green.py \
  /etc/nasj-bluegreen/config.json \
  /var/lib/nasj-bluegreen/deploy.json -- \
  /usr/local/sbin/nasj-bluegreen-prototype \
  /etc/nasj-bluegreen/config.json deploy \
  ce26278c4311d26479b75e8df710ee36d2f3762b
```

Result: `DEPLOY_READY slot=green`; candidate API readiness `1.822 s`, web readiness
`0.528 s`, Nginx traffic switch `0.049 s`, old Nginx worker drain `0.032 s`. Public API and
web probes had zero failures. Both slot services and workers overlapped temporarily; after
the drain only green remained active. The previous immutable blue release remained retained.

The corrected manual rollback used:

```sh
sudo /usr/local/bin/measure-blue-green.py \
  /etc/nasj-bluegreen/config.json \
  /var/lib/nasj-bluegreen/rollback-qualified.json -- \
  /usr/local/sbin/nasj-bluegreen-prototype \
  /etc/nasj-bluegreen/config.json rollback
```

Result: `ROLLBACK_READY`, active slot blue, public readiness restored, and zero failed API
or web probes. An earlier rollback attempt exposed a 1-second window with four API 502s:
rollback switched Nginx before checking the old slot's private readiness. The controller
now checks both old private ports before switching back; the corrected rollback measured
zero probe failures.

## Resource measurements

One 10-second steady website sample and the successful dual-slot operation ran on the same
guest class and database snapshot. The full matched trial matrix has not started.

| Measurement | Steady blue baseline | Blue/green deployment | Corrected rollback peak |
| --- | ---: | ---: | ---: |
| Peak tracked service cgroup memory | 672,477,184 B | 1,149,431,808 B | 971,689,984 B |
| Peak CPU across tracked service cgroups | 2.57% | 84.56% | 98.87% |
| Maximum PostgreSQL connections | 8 | 8 | 9 |
| Public API/web readiness failures | 0 / 0 | 0 / 0 | 0 / 0 |
| API readiness p95 during sample | 2.523 ms | 16.068 ms | 25.011 ms |
| Web readiness p95 during sample | 3.133 ms | 11.928 ms | 17.762 ms |

The deployment peak added `476,954,624 B` (about 455 MiB, 71%) of tracked cgroup memory
over the steady sample. The measured application and database cgroups stayed below the
guest's available memory, with no observed OOM event. Startup and rollback CPU peaks are
high on two vCPUs; these short runs do not establish the website p95 acceptance gate or
safe sustained capacity.

The API/web readiness p95 values above are probe latency, not website request p95. No
website request mix or load generator was run in this phase.

## Fault and recovery results

Each candidate fault ran in a separate disposable guest clone with its own one-time D5
claim. `readiness_timeout` was set to five seconds in the fault clones.

| Fault | Injection | Observed result |
| --- | --- | --- |
| API startup failure | Green API systemd drop-in replaced `ExecStart` with `/bin/false` | Deployment exited 1 with readiness deadline; `ROLLBACK_READY`; blue stayed public-ready; 0 API/web public probe failures. |
| Candidate readiness failure | Green API environment overrode its port to `3199` while controller probed `3103` | Deployment exited 1 at the five-second readiness deadline; `ROLLBACK_READY`; blue stayed public-ready; 0 API/web public probe failures. |
| Invalid Nginx config | Test-only wrapper appended an invalid directive to the generated green route include before invoking real `nginx -t` | Nginx validation failed; controller returned `ROLLBACK_READY`; active route and state returned to blue; public readiness passed; no pending operation remained. |
| Rollback after successful traffic switch | Ran `rollback` after the measured blue-to-green deployment | `ROLLBACK_READY`; active blue; 0 API/web public probe failures. |
| Interrupted-operation recovery | Persisted a `candidate_starting` pending phase, then invoked `recover` | `RECOVERY_ROLLBACK_READY`; pending state removed; blue API readiness passed. |
| Reboot recovery | Rebooted with a retained blue state and the recovery service enabled | `RECOVERY_READY slot=blue`; PostgreSQL, recovery unit, blue API/web/worker, and prototype Nginx active; public API readiness returned `{"status":"ready"}`. |
| Duplicate/stale artifact | Reissued the same D5 candidate after its one-time claim was consumed | `PROVENANCE_REPLAY_REJECTED`; blue remained public-ready. |
| Worker singleton lock | Attempted a competing worker with `flock -n` while blue owned the lock | Competing command exited `1`; blue worker remained active; job status reported zero failed jobs. |

The first reboot attempts also found and corrected three recovery sandbox gaps: volatile
slot environment files needed regeneration, Nginx validation needed its `/var/lib/nginx`
and `/var/log/nginx` paths writable, and atomic release-link replacement needed the `/srv`
parent writable. The final reboot check passed after those corrections.

## Backup and schema notes

The D5 backup hook eventually completed on the disposable environment. Its local encrypted
archive was restored in an isolated PostgreSQL cluster, and the offsite receipt was
written. The database was initially seeded with the candidate's 44 packaged migrations
before the corrected backup disk was attached; therefore this phase did **not** demonstrate
a pre-migration backup on that initial schema setup. The candidate and retained release
have the same migration set, and the deployment's schema check passed without applying
migrations during cutover. The controller's explicit approval and backup-hook gate remains
implemented but still needs independent qualification on an intentionally pending migration.

## Limits and next gate

- No application streaming/SSE endpoint was found in the packaged NASJ release; the measured
  32 ms drain had no long-lived stream. Existing stream completion is unqualified.
- No website load generator, request latency distribution, I/O pressure, assistant load,
  RabbitMQ, queue-depth measurement, or OOM/resource-exhaustion injection was run.
- Backup and isolated restore were observed, but the successful local restore occurred after
  initial schema setup; it is not a pre-migration backup pass.
- No five-trial distribution, 20-trial matrix, production rollout, merge, or PR change was
  performed. AI-P2 remains unqualified.
- Hosted CI was not run for this local prototype commit.
