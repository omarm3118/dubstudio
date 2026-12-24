# Moves the AI models from the test folder into the installed DubStudio. Nothing is downloaded or duplicated.
param($src="$HOME\DubStudio\.dev\data\models", $dst="$env:LOCALAPPDATA\DubStudio\models")
$ErrorActionPreference='Stop'
if ((Get-Item $src).LinkType) { 'The models were already moved.'; return }
New-Item -ItemType Directory -Force $dst | Out-Null
$before=Get-ChildItem $src -Recurse -File | Measure-Object Length -Sum
$moved=0
foreach ($m in Get-ChildItem $src -Directory) {
  if (Test-Path "$dst\$($m.Name)") { "Skipped $($m.Name): the app already has a folder for it."; continue }
  Move-Item $m.FullName $dst; $moved++; "Moved $($m.Name)"
}
$left=@(Get-ChildItem $src -Recurse -File).Count
if ($left -eq 0) { Remove-Item $src -Recurse -Force; New-Item -ItemType Junction -Path $src -Target $dst | Out-Null }
$after=Get-ChildItem $dst -Recurse -File | Measure-Object Length -Sum
"Done: $moved models moved, $left files left behind, $([math]::Round($after.Sum/1GB,1)) GB now in the app (started with $([math]::Round($before.Sum/1GB,1)) GB)."
