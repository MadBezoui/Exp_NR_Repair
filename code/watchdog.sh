#!/bin/bash
# Detached watchdog (every 10 min): relaunches code/pipeline.sh if it is not running and not finished, and logs
# CPU/RAM to results/logs/watchdog.log. Exits once the pipeline is done.
cd "$(dirname "$0")/.."
L=results/logs/watchdog.log
while [ ! -f results/logs/stages/S7_final.done ]; do
  n=$(powershell -NoProfile -c "(Get-CimInstance Win32_Process -Filter \"Name='bash.exe'\" | ? { \$_.CommandLine -match 'code/pipeline\.sh' -and \$_.CommandLine -notmatch 'shell-snapshots' }).Count")
  msg="$(date +%m-%d_%H:%M) pipeline_procs=$n stages=$(ls results/logs/stages 2>/dev/null | tr '\n' ' ')"
  if [ "$n" = "0" ]; then
    find results/raw results/timing/raw -name "*.running" -delete 2>/dev/null
    powershell -NoProfile -c "Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = '\"C:\Program Files\Git\bin\bash.exe\" \"$(pwd)/code/pipeline.sh\"' } | Out-Null"
    msg="$msg RELAUNCHED-pipeline"
  fi
  msg="$msg $(powershell -NoProfile -c "'freeRAM={0:N1}GB' -f ((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB)")"
  echo "$msg" >> $L
  sleep 600
done
echo "$(date +%m-%d_%H:%M) pipeline finished, watchdog exits" >> $L
