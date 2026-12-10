#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID == 0 && ${NASJ_BLUEGREEN_DISPOSABLE:-} == true && $(hostname -s) == nasj-staging ]] || {
  echo 'Refusing installation outside the explicitly authorized disposable nasj-staging guest' >&2
  exit 1
}
source_root=$(cd "$(dirname "$0")" && pwd)
repo_root=$(cd "$source_root/../../.." && pwd)
install -d -o root -g root -m 0700 /etc/nasj-bluegreen /var/lib/nasj-bluegreen /run/nasj-bluegreen
install -o root -g root -m 0755 "$repo_root/scripts/deploy/blue-green-prototype.py" /usr/local/sbin/nasj-bluegreen-prototype
install -o root -g root -m 0755 "$repo_root/scripts/deploy/measure-blue-green.py" /usr/local/bin/measure-blue-green.py
install -o root -g root -m 0755 "$repo_root/scripts/deploy/qualification-resource-policy.py" /usr/local/bin/qualification-resource-policy.py
install -o root -g root -m 0755 "$source_root/nasj-bluegreen-web" /usr/local/libexec/nasj-bluegreen-web
install -o root -g root -m 0755 "$source_root/nasj-bluegreen-worker" /usr/local/libexec/nasj-bluegreen-worker
install -o root -g root -m 0644 "$source_root/nginx.conf" /etc/nasj-bluegreen/nginx.conf
for unit in nasj-api@.service nasj-web@.service nasj-worker@.service nasj-bluegreen-nginx.service nasj-bluegreen-recover.service; do
  install -o root -g root -m 0644 "$source_root/$unit" "/etc/systemd/system/$unit"
done
install -o root -g root -m 0644 "$source_root/nasj-bluegreen.conf" /etc/tmpfiles.d/nasj-bluegreen.conf
if [[ ! -e /etc/nasj-bluegreen/config.json ]]; then
  install -o root -g root -m 0600 "$source_root/config.json.example" /etc/nasj-bluegreen/config.json
  echo 'Edit /etc/nasj-bluegreen/config.json for this disposable guest before use.' >&2
fi
systemctl daemon-reload
systemd-tmpfiles --create /etc/tmpfiles.d/nasj-bluegreen.conf
systemctl enable nasj-bluegreen-recover.service >/dev/null
systemd-analyze verify /etc/systemd/system/nasj-api@.service /etc/systemd/system/nasj-web@.service \
  /etc/systemd/system/nasj-worker@.service /etc/systemd/system/nasj-bluegreen-nginx.service \
  /etc/systemd/system/nasj-bluegreen-recover.service
echo 'BLUE_GREEN_PROTOTYPE_INSTALLED_NOT_STARTED'
