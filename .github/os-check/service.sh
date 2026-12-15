#!/usr/bin/env bash
# Starts or stops the installed engine's macOS service and waits for it (test branch only; Windows uses
# service.ps1, since git may check this file out with CRLF there).
# macOS: the launchd daemon com.oie.oieservice from /Library/LaunchDaemons; bootstrap starts it (RunAtLoad),
# bootout stops it. launchd sends SIGKILL if the job has not exited within its ExitTimeOut after SIGTERM (the
# plist's value, or launchd's own default), so the stop time is printed.
# Usage: service.sh start|stop|term   (term: SIGTERM straight to the engine process, no launchd timeout)
set -euo pipefail
action=$1

started=$(date +%s)
engine_running() { pgrep -f 'com\.mirth\.connect\.server\.launcher|Applications/Open Integration Engine/' >/dev/null; }
port_open() { nc -z 127.0.0.1 8443 >/dev/null 2>&1; }
since=$(date '+%Y-%m-%d %H:%M:%S')
launchd_log() {
    echo "--- launchd's log for com.oie.oieservice since $since:"
    sudo log show --start "$since" --style compact --info --debug --predicate 'process == "launchd" AND (eventMessage CONTAINS[c] "oieservice" OR eventMessage CONTAINS[c] "sigkill" OR eventMessage CONTAINS[c] "exit timeout" OR eventMessage CONTAINS[c] "did not exit")' 2>/dev/null | grep -v '^Timestamp' | tail -40 || true
}
wait_gone() {
    for _ in $(seq 1 300); do engine_running || break; sleep 1; done
    if engine_running; then echo "the engine process is still running"; exit 1; fi
    echo "stopped: engine process gone after $(( $(date +%s) - started )) s"
    launchd_log
}

if [ "$action" = start ]; then
    # A job stopped by SIGTERM stays loaded, and bootstrap refuses a loaded job: unload it first.
    sudo launchctl bootout system/com.oie.oieservice >/dev/null 2>&1 || true
    sudo launchctl bootstrap system /Library/LaunchDaemons/com.oie.oieservice.plist
    sleep 2
    echo "--- launchctl print system/com.oie.oieservice:"
    sudo launchctl print system/com.oie.oieservice 2>&1 | head -60 || true
    for _ in $(seq 1 300); do port_open && break; sleep 2; done
    port_open || { echo "the engine did not open port 8443"; exit 1; }
    pgrep -fl 'com\.mirth\.connect\.server\.launcher|Applications/Open Integration Engine/' | cut -c1-300 || true
    echo "started: port 8443 open after $(( $(date +%s) - started )) s"
elif [ "$action" = stop ]; then
    sudo launchctl bootout system/com.oie.oieservice
    wait_gone
elif [ "$action" = term ]; then
    pids=$(pgrep -f 'Applications/Open Integration Engine/oieservice' || true)
    [ -n "$pids" ] || { echo "no engine process to stop"; exit 1; }
    echo "SIGTERM to $pids"
    sudo kill -TERM $pids
    wait_gone
else
    echo "usage: service.sh start|stop|term" >&2
    exit 2
fi
