#!/usr/bin/env bash
set -eu
script_dir="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
exec "$script_dir/install.sh" "$@"
