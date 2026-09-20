#!/bin/sh
set -eu

# Docker socket access is root-equivalent, but the HTTP process itself must
# not run as root. Join only the socket's group, make the dedicated scratch
# root writable, then drop to the sandbox account before Uvicorn starts.
socket_gid="$(stat -c '%g' /var/run/docker.sock)"
if ! getent group "$socket_gid" >/dev/null 2>&1; then
  groupadd -g "$socket_gid" docker-socket
fi
socket_group="$(getent group "$socket_gid" | cut -d: -f1)"
usermod -aG "$socket_group" sandbox
mkdir -p /workdirs
chown sandbox:sandbox /workdirs
# setpriv preserves the socket group assigned above while dropping the HTTP
# service itself to the unprivileged account.  Unlike `su -c`, it forwards
# the Uvicorn command without shell positional-parameter surprises.
exec setpriv --reuid=sandbox --regid=sandbox --init-groups -- "$@"
