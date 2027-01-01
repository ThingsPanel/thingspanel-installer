#!/bin/sh
set -eu
: "${TP_AUTOMATION_SERVICE_TOKEN:?required}"
: "${TP_SOURCE_DEPLOYMENT_ID:?required}"
# As PID 1, ash ignores TERM unless it has an explicit handler.
# Let the in-flight request finish; never issue another tick after TERM.
stopping=0
trap 'stopping=1' TERM INT
while [ "$stopping" = 0 ]; do
  if diagnostic=$(wget -O /dev/null --timeout=10 \
      --header="Authorization: Bearer $TP_AUTOMATION_SERVICE_TOKEN" \
      --header="X-Automation-Deployment: $TP_SOURCE_DEPLOYMENT_ID" \
      --header='Content-Type: application/json' --post-data='{}' \
      http://encore-api:14000/internal/automation/tick 2>&1); then
    unset diagnostic
  else
    rc=$?
    # Do not print wget output. It can contain request or response details.
    case "$diagnostic" in
      *" 401 "*|*" 403 "*) reason=authorization ;;
      *" 4"[0-9][0-9]" "*) reason=http4xx ;;
      *" 5"[0-9][0-9]" "*) reason=http5xx ;;
      *"timed out"*|*"timeout"*) reason=timeout ;;
      *"bad address"*|*"resolve"*) reason=dns ;;
      *"refused"*) reason=refused ;;
      *) reason=transport_or_unknown ;;
    esac
    printf 'Automation scheduler request failed category=%s wget_exit=%s\n' "$reason" "$rc" >&2
    exit 1
  fi
  [ "$stopping" = 0 ] || break
  touch /tmp/last-tick-ok
  sleep 5
done
