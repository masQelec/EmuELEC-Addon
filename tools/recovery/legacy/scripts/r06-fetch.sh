#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."
mkdir -p sources/cores
failed=0
while IFS=$'\t' read -r name repo revision license; do
    file="sources/cores/$name-$revision.tar.gz"
    if [[ ! -s $file ]]; then
        if curl -fsSL --connect-timeout 10 --max-time 120 "https://codeload.github.com/$repo/tar.gz/$revision" -o "$file.part"; then
            mv "$file.part" "$file"
        else
            failed=1
        fi
    fi
done < audit/r06/revisions.tsv
exit "$failed"
