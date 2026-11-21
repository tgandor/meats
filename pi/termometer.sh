#!/bin/bash

ensure_module() {
    if ! lsmod | grep $1 > /dev/null; then
        echo "Loading $1 module (consider adding it to /etc/modules to load on boot)"
        sudo modprobe $1
    else
        echo "$1 module already loaded"
    fi
}

if ! grep "dtoverlay=w1-gpio" /boot/firmware/config.txt > /dev/null; then
    echo "Enabling w1-gpio in /boot/firmware/config.txt"
    echo "dtoverlay=w1-gpio" | sudo tee -a /boot/firmware/config.txt
    echo "Reboot to enable w1-gpio. Or use raspi-config to enable it next time."
    exit 1
fi

ensure_module wire
ensure_module w1-gpio
ensure_module w1-therm

echo "Devices found:"
ls /sys/bus/w1/devices/

if [ -z `ls /sys/bus/w1/devices/ | grep 28-` ]; then
    echo "No DS18B20 devices found"
    exit 1
fi

awk -F= '/t=/ {print "Temperature: " $2/1000 " °C"}' /sys/bus/w1/devices/28-*/w1_slave
