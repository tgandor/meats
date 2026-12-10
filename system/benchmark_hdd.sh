#!/bin/bash

if ! id -nG | grep -qw sudo; then
    echo "You must have sudo to run hdparm."
    echo "Performing basic user tests in PWD instead."

    size_mb=1024

    # 1. Zapis
    start=$EPOCHREALTIME
    dd if=/dev/zero of=./testfile bs=1M count="$size_mb" conv=fdatasync,notrunc status=none
    end=$EPOCHREALTIME

    awk -v s="$start" -v e="$end" -v mb="$size_mb" 'BEGIN {
        dt = e - s
        if (dt <= 0) dt = 0.000001
        printf "Write time: %.3f s, speed: %.2f MB/s\n", dt, mb / dt
    }'

    # 2. Odczyt (uwaga: dane mogą być w page cache, jeśli mieszczą się w wolnym RAM)
    start=$EPOCHREALTIME
    cat ./testfile > /dev/null
    end=$EPOCHREALTIME

    awk -v s="$start" -v e="$end" -v mb="$size_mb" 'BEGIN {
        dt = e - s
        if (dt <= 0) dt = 0.000001
        printf "Read time:  %.3f s, speed: %.2f MB/s (mogło czytać z cache)\n", dt, mb / dt
    }'

    rm -f ./testfile
    exit 0
fi

if [ "$1" == "" ] ; then
    # get root device
    device=`mount | awk '/on \/ type/{print $1}'`
else
    device=$1
fi

sudo hdparm -t --direct $device
