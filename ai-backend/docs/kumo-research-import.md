# K02 private Kumo research importer

Run these commands from the AI backend Git worktree with Python 3.12 or later. Set the source to the directory that contains all four frozen originals and select an owner-controlled storage location. The default store is `~/.local/share/nasj/research/kumo/packages/sha256`. Use a dedicated directory outside public, production discovery, deployment, container build, and Git roots.

```sh
source_dir=/path/to/frozen/research
store_dir="$HOME/.local/share/nasj/research/kumo/packages/sha256"
export PYTHONPATH=src
python -m nasj_ai.research.kumo_import validate --source "$source_dir" --json
python -m nasj_ai.research.kumo_import import --dry-run --source "$source_dir" --storage "$store_dir" --json
python -m nasj_ai.research.kumo_import import --source "$source_dir" --storage "$store_dir" --json
python -m nasj_ai.research.kumo_import verify --storage "$store_dir" --json
python -m nasj_ai.research.kumo_import status --storage "$store_dir" --json
```

`validate` and `--dry-run` read the source without creating a store. `verify` and `status` verify the published bytes and receipt. A repeat `import` validates the supplied originals and the published package before returning `ALREADY_IMPORTED`. Success uses exit 0. Argument errors use 2. JSON error statuses on stderr use 3 for integrity failure, 4 for security rejection, 5 for insufficient space, 6 for source or storage failure, and 7 for package absent.

## Trusted package version

The CLI fixes the expected identities in source code. Neither the downloaded checksum companion nor manifest can substitute a different trust anchor.

| Artifact | SHA-256 |
| --- | --- |
| Archive | `3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea` |
| Checksum companion | `6aaf26afd039cd9ee71046a2f28a655380d4507bb251cf9cca2ad66b1bd90b51` |
| Export report | `33b901ea57f16e7278e10c2c66c2ae2ab3217569fa2f4176b173f61a62e2daa2` |
| Final audit | `5a8adcf20941d4a0714dd5743ba5061dee0d03c1c0cabb7687702d1a546f1be6` |
| Canonical checkpoint | `bc34ee8b858bdd87f00e638c302c68dda09068610486c6817d2d80a009680002` |
| Frozen thresholds | `f6bb423c44c8de7c2d43d91c93976e6db826c4d760ec9a61e265f9e0e641d7dc` |

The stream reader accepts one gzip member and bounded tar type-0 files with the observed local PAX `mtime` and `path` records. It rejects extensions outside this subset, invalid effective paths, file and directory collisions, duplicate members, links, special entries, and malformed termination. The compressed archive size is pinned at 474,994,879 bytes. The decoder bounds decompressed reads to 531 MiB. Individual files are limited to 128 MiB, JSON documents to 256 KiB, PAX records to 1 KiB, and paths to 240 characters. The inventory is pinned at 295 logical members and 293 PAX headers. Each indexed payload and the named evidence links are validated before publication. Archived source and weights are opaque bytes.

## Storage, publication, and recovery

```text
sha256/
  .lock-<archive hash>
  .staging-<archive hash>/       # only during an import or after interruption
  <archive hash>/
    original/                   # four inputs preserved byte-for-byte
    artifacts/                  # 293 indexed files plus index and README
    receipt.json
```

The importer checks owner-only permissions, rejects unsafe destinations, and requires at least 4 GiB free for a new publication. Under a digest-scoped POSIX lock it copies sources into private staging, verifies the staged source hashes, extracts only into the staged tree, checks the extracted inventory and hashes, and writes a receipt. It syncs the staged files and directories and publishes the candidate directory with a same-filesystem rename. It then verifies the installed package. The lock file persists for safe locking across invocations.

After interruption, rerun the same command. It removes an empty reserved stage or a stage carrying the importer ownership marker while holding the lock. Output includes `recovered_interrupted_import`. A nonempty stage with an unknown marker or an inconsistent completed package causes a failure. Investigate and preserve that directory separately before retrying. The importer leaves completed packages intact. Immutability is enforced by publication and verification behavior, with filesystem access controlled by the storage owner.

Receipt schema 1 records the deterministic archive identity, original and derived hashes, counts, static verification results, scientific limitations, research policy flags, UTC timestamp, Git HEAD, importer version, and final status. The receipt identity hashes the canonical receipt fields before adding the identity field. The CLI also returns the hash of the completed receipt file. Receipt verification compares its research fields with the validated originals. The local receipt carries no signature or human approval.

## Local acceptance on 2026-12-08

The real package passed validation, import, and post-publication verification. A separate reader compared all 295 published files to the archive and independently checked 293 indexed hashes and sizes, 195 protected hashes, and 58 evidence links. The original Desktop files retained their hashes, sizes, inodes, and modification times. The store contained exactly one completed package after reimport and every stored entry had owner-only permissions.

| Operation | Observed time |
| --- | ---: |
| Validate | 3.375 s |
| Initial import, including post-publication verification | 7.898 s |
| Verify | 3.566 s |
| Repeat import with full verification | 6.811 s |

The store occupied 1,005,346,816 allocated bytes. The package used 1,004,672,341 apparent bytes. Initial import and repeat import returned receipt identity `876dabad73b74d916bb6141f1e75a51414cedf9da3bd9a96591d678b85ffbcb6` and receipt SHA-256 `c9e103172ba85f8586a12d6caf48a903e1cdb9c73b26bd9edf6fc929376e3792`. Git HEAD in the receipt identifies the approved base from which the local importer changes were tested.

## Traceability and limits

| Requirement | K02 evidence |
| --- | --- |
| M01 | Local frozen research index, dataset-related evidence, and historical lineage validated and retained by digest. Dataset reconstruction and byte reproducibility remain unqualified. |
| M02 | Local private content-addressed retention, atomic publication, interrupted-stage recovery, and receipt verification exercised. Hosted storage, redistribution rights, and production releases remain open. |

The seed-42 training replay failed. Bitwise reproducibility, full computational reproduction, clean-environment restoration, and clinical validation remain unqualified. Raw datasets and the upstream repository snapshot are absent. Evaluation partitions are consumed. Publication provenance and redistribution permissions require verification. CPU and GPU decision equivalence is unestablished. The package includes derived participant-level research evidence and remains private research only. Production and public redistribution approvals are false.
