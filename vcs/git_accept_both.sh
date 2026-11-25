#!/bin/bash

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <file>"
    exit 1
fi

sed -i '/^\(<<<<<<<\|=======\|>>>>>>>\)/d' "$1"

echo "Checking conflict markers in working tree..."

git grep -n -E '^(<<<<<<<|>>>>>>>)'
