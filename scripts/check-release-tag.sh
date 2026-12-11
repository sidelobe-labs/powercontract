#!/usr/bin/env bash
set -euo pipefail

tag=${1:?expected a release tag}
if git ls-remote --exit-code --refs --tags origin "refs/tags/$tag" >/dev/null; then
    echo "tag $tag already exists" >&2
    exit 1
else
    status=$?
    # Only exit code 2 means the remote was reachable and the ref was absent.
    if [ "$status" -ne 2 ]; then
        echo "could not check tag $tag on origin" >&2
        exit "$status"
    fi
fi
