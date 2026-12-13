#!/bin/sh
# Give large generated translation units the available stack headroom.
# macOS's hard limit can be slightly below 64 MiB; do not request infinity.
set -eu
task_stack_limit=$(ulimit -H -s)
ulimit -S -s "$task_stack_limit"
exec "$@"
