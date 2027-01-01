#!/bin/sh
set -eu
: "${TP_AUTOMATION_SERVICE_TOKEN:?required}"
: "${TP_SOURCE_DEPLOYMENT_ID:?required}"
# As PID 1, ash ignores TERM unless it has an explicit handler.
# Let the in-flight request finish; never issue another tick after TERM.
stopping=0
trap 'stopping=1' TERM INT
while [ "$stopping" = 0 ]; do
  if ! wget -q -O /dev/null --timeout=10 \
      --header="Authorization: Bearer $TP_AUTOMATION_SERVICE_TOKEN" \
      --header="X-Automation-Deployment: $TP_SOURCE_DEPLOYMENT_ID" \
      --header='Content-Type: application/json' --post-data='{}' \
      http://encore-api:14000/internal/automation/tick; then
    echo 'Automation scheduler request failed' >&2
    exit 1
  fi
  [ "$stopping" = 0 ] || break
  touch /tmp/last-tick-ok
  sleep 5
done
