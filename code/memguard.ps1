# Memory guard (detached): every 20 s, if free RAM < 3 GB, kills the run_scenario process with the largest working set
# (its part is redone later by the campaign/second pass) and logs it to results\logs\memguard.log.
$log = Join-Path (Split-Path $PSScriptRoot -Parent) 'results\logs\memguard.log'
while ($true) {
  $free = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
  if ($free -lt 3) {
    $ids = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ? { $_.CommandLine -match 'run_scenario' }
    $big = $ids | % { $p = Get-Process -Id $_.ProcessId -EA SilentlyContinue; if ($p) { [pscustomobject]@{Id=$_.ProcessId; WS=$p.WorkingSet64; Cmd=($_.CommandLine -replace '.*run_scenario.py" ','')} } } | sort WS -Desc | select -First 1
    if ($big) {
      taskkill /PID $big.Id /T /F | Out-Null
      Add-Content $log ("{0:MM-dd HH:mm:ss} free={1:N1}GB killed pid={2} ws={3:N1}GB {4}" -f (Get-Date), $free, $big.Id, ($big.WS/1GB), $big.Cmd)
    }
  }
  Start-Sleep 20
}
