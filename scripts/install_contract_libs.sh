#!/bin/sh
# Install pinned Solidity libraries into code/contracts/lib/ (untracked).
# Pins and their source are recorded in docs/TOOLCHAIN.md.
#
# Behaviour:
#   - missing library: shallow-fetch the exact commit and check it out
#   - present at the pinned commit: leave it alone
#   - present at any other commit, or not a git checkout: fail, change nothing
# The script never deletes an existing directory.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
LIB="$ROOT/code/contracts/lib"
mkdir -p "$LIB"

install_pinned() {
    name=$1
    url=$2
    commit=$3
    dir="$LIB/$name"

    if [ -e "$dir" ]; then
        if ! head=$(git -C "$dir" rev-parse HEAD 2>/dev/null); then
            echo "error: $dir exists but is not a git checkout; remove it yourself and rerun" >&2
            return 1
        fi
        if [ "$head" = "$commit" ]; then
            echo "ok: $name already at $commit"
            return 0
        fi
        echo "error: $name is at $head, expected $commit; remove it yourself and rerun" >&2
        return 1
    fi

    echo "installing $name at $commit"
    git init -q "$dir"
    git -C "$dir" remote add origin "$url"
    git -C "$dir" fetch -q --depth 1 origin "$commit"
    git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
    head=$(git -C "$dir" rev-parse HEAD)
    if [ "$head" != "$commit" ]; then
        echo "error: $name checked out $head, expected $commit" >&2
        return 1
    fi
    echo "ok: $name installed at $commit"
}

# OpenZeppelin Contracts v5.4.0
install_pinned openzeppelin-contracts \
    https://github.com/OpenZeppelin/openzeppelin-contracts.git \
    c64a1edb67b6e3f4a15cca8909c9482ad33a02b0

# forge-std v1.16.2
install_pinned forge-std \
    https://github.com/foundry-rs/forge-std.git \
    bf647bd6046f2f7da30d0c2bf435e5c76a780c1b
