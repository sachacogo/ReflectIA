#!/bin/bash
cd ~/reflect
export DISPLAY=:0
pkill -9 -f chromium 2>/dev/null
python3 interface.py &
sleep 45
chromium --app=http://localhost:8000 --disable-gpu 2>/dev/null &
wait
