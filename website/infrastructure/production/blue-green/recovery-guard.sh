#!/usr/bin/env bash
set -Eeuo pipefail
exec /usr/bin/python3 /usr/local/libexec/nasj-bluegreen-recover.py --config /etc/nasj/bluegreen/adapter.json --lock /var/lib/nasj-deploy/deploy.lock --startup
