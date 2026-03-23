#!/bin/bash

interface='hodr.server.Control'
member='acquisition_finished'

# listen for playingUriChanged DBus events,
# each time we enter the loop, we just got an event
# so handle the event, e.g. by printing the artist and title
# see rhythmbox-client --print-playing-format for more output options

dbus-monitor --profile "interface='$interface',member='$member'" |
while read -r line; do
  #echo "Event received: $line"
  # Check if the line contains the expected event
  if [[ $line == *"acquisition_finished"* ]]; then
    echo "Acquisition finished event detected."
  
    /home/ru-admin/miniforge3/envs/ranses/bin/python3 /home/ru-admin/RAMSES2/hodr_ramses.py
    echo "Event processed, script executed."
  fi
done
