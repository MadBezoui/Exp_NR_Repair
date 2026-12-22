# Starts the campaigns as processes detached from the terminal (parent: WMI), so they survive its end.
$bash = 'C:\Program Files\Git\bin\bash.exe'
$root = Split-Path $PSScriptRoot -Parent
$cmds = @(
  "cd '$root'; echo restart full `$(date) >> results/logs/campaign.log; POOL_SAT=12 POOL_CP=3 python code/campaign.py full 60 3 > results/logs/full.out 2>&1",
  "cd '$root'; POOL_SAT=3 POOL_CP=1 PARTS_SAT=mip PARTS_CP= python code/campaign.py mipall 60 1 >> results/logs/mipall.out 2>&1",
  "cd '$root'; POOL_SAT=1 POOL_CP=1 PARTS_SAT=sat,exp PARTS_CP= python code/campaign.py ext 60 >> results/logs/ext_early.out 2>&1",
  "cd '$root'; bash code/chain.sh",
  "cd '$root'; bash code/chain2.sh"
)
foreach ($c in $cmds) {
  $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = "`"$bash`" -c `"$($c -replace '"','\"')`"" }
  "{0} pid={1} : {2}" -f $r.ReturnValue, $r.ProcessId, $c.Substring(0, [Math]::Min(90, $c.Length))
}
