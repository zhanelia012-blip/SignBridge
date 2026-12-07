#!/usr/bin/env bash
set -uo pipefail

cd "$(dirname "$0")"
if bash ./run.sh; then
  status=0
else
  status=$?
fi

if [[ $status -ne 0 ]]; then
  echo
  echo "SignBridge іске қосылмады. Терезені жабу үшін Enter басыңыз."
  read -r _
fi

exit "$status"
