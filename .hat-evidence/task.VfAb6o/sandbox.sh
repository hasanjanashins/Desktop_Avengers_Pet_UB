#!/bin/bash
set -eu
mode=$1
workspace=$2
evidence=$3
shift 3
base=(/usr/bin/bwrap --unshare-all --unshare-user --disable-userns --die-with-parent
      --new-session --clearenv --proc /proc --dev /dev
      --ro-bind /usr /usr --symlink usr/bin /bin
      --symlink usr/lib /lib --symlink usr/lib64 /lib64
      --ro-bind /etc/passwd /etc/passwd --ro-bind /etc/group /etc/group
      --tmpfs /tmp --tmpfs /run --dir /unrelated
      --setenv PATH /usr/bin:/bin --setenv SHELL /bin/bash --setenv LANG C.UTF-8
      --setenv XDG_STATE_HOME /tmp/state --setenv PYTHONPYCACHEPREFIX /tmp/pycache
      --ro-bind "$evidence/guest.sh" /guest.sh)
if [[ $mode == worker ]]; then
    exec "${base[@]}" --bind "$workspace" /workspace \
        --ro-bind "$workspace/tests" /workspace/tests \
        --ro-bind "$workspace/assets" /workspace/assets \
        --bind "$evidence/$1/home" /home/bench \
        --setenv HOME /home/bench --setenv XDG_CONFIG_HOME /home/bench/.config \
        --setenv OPENCODE_DISABLE_AUTOUPDATE true \
        --ro-bind "$evidence/worker.json" /home/bench/.config/opencode/opencode.json \
        --ro-bind /home/dum-e/.opencode/bin/opencode /oc \
        --ro-bind "$evidence/o.sock" /ollama.sock \
        --ro-bind "$evidence/relay.py" /relay.py --chdir /workspace \
        /bin/bash /guest.sh /oc "${@:2}"
else
    directory=/workspace
    validation=(/usr/bin/timeout -k 1 30 /usr/bin/python3 "$@")
    if [[ $mode == cli ]]; then
        directory=/unrelated
        validation=(/bin/bash -c 'rc=0; /usr/bin/timeout -k 1 10 /usr/bin/python3 "$@" || rc=$?; if [[ -e $XDG_STATE_HOME ]]; then echo "Unexpected state creation" >&2; exit 91; fi; exit "$rc"' cli "$@")
    fi
    exec "${base[@]}" --tmpfs /home --setenv HOME /home/bench \
        --ro-bind "$workspace" /workspace --chdir "$directory" \
        /bin/bash /guest.sh "${validation[@]}"
fi
