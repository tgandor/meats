#!/bin/bash

if ! which smem >/dev/null ; then
    echo "Install smem"
    exit 1
fi

smem -rs swap | awk '$(NF-3) > 0'
