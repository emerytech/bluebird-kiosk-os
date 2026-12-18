#!/usr/bin/env bash
# Reusing an old boot menu or payload could restore destructive behaviour.
set -eu
exec "$(dirname "$0")/build-iso.sh"
