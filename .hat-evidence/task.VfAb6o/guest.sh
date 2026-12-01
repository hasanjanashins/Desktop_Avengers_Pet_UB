#!/bin/bash
set -eu
mkdir -p /tmp/oc
if [[ -S /ollama.sock ]]; then
    /usr/bin/python3 -I -B /relay.py > /tmp/relay-ready &
    for ((i=0; i<100; ++i)); do
        [[ -s /tmp/relay-ready ]] && break
        sleep .05
    done
    [[ -s /tmp/relay-ready ]]
fi
exec "$@"
