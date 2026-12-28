# Only operate on a dedicated automation object, never GetActiveObject.
$ErrorActionPreference='Stop'
$root=(Get-Location).ProviderPath
$original=@(Get-Process -Name multisim -ErrorAction SilentlyContinue | ForEach-Object {$_.Id})
$app=New-Object -ComObject MultisimInterface.MultisimApp
$app.LogFile=(Join-Path $root 'startup.log')
$connected=$false
try {
  $app.Connect()
  if (-not $app.IsConnected) { throw 'COM connection failed' }
  $connected=$true
  $new=@(Get-Process -Name multisim -ErrorAction SilentlyContinue | Where-Object { $_.Id -notin $original })
  if ($new.Count -ne 1) {throw 'Cannot isolate automation instance'}
  Write-Output "Owned instance $($new[0].Id)"
  $c=$app.NewFile()
  # NewFile can return before the transient engine is ready on a cold start.
  Start-Sleep -Milliseconds 1300
  $c.DoCommandLine((Join-Path $root 'commands.txt'),(Join-Path $root 'simulation.log'))
  $size=-1
  for($i=0;$i -lt 300;$i++){
    Start-Sleep -Milliseconds 100
    if(Test-Path -LiteralPath (Join-Path $root 'data.raw')){
      $now=(Get-Item -LiteralPath (Join-Path $root 'data.raw')).Length
      if($now -gt 0 -and $size -eq $now){break}
      $size=$now
    }
    if ($i -gt 18 -and (Select-String -LiteralPath (Join-Path $root 'simulation.log') -Pattern '^Error:' -Quiet -ErrorAction SilentlyContinue)) {break}
  }
  if (-not (Test-Path -LiteralPath (Join-Path $root 'data.raw'))) {throw 'Missing analysis output'}
} finally {
  if ($connected) {
    $app.Disconnect()
    if ($new.Count -eq 1) { $null=$new[0].WaitForExit(8000) }
  }
}