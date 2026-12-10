# Zet het commando `vor` in PowerShell op je Windows-computer. Eén keer draaien:
#   powershell -ExecutionPolicy Bypass -File vor.ps1 -Adres <ip-adres van de Vör-machine>
param([Parameter(Mandatory)][string]$Adres)

$ssh = "$HOME\.ssh"
$sleutel = "$ssh\vor_sleutel"
New-Item -ItemType Directory -Force $ssh | Out-Null

if (-not (Test-Path $sleutel)) { ssh-keygen -q -t ed25519 -f $sleutel -N '""' }

if (-not (Select-String -Path "$ssh\config" -Pattern '^Host vor$' -Quiet -ErrorAction SilentlyContinue)) {
    Add-Content "$ssh\config" "`nHost vor`n  HostName $Adres`n  User vor`n  IdentityFile ~/.ssh/vor_sleutel"
}

$functie = 'function vor { ssh -t -o LogLevel=ERROR vor (".local/bin/vor praat " + ($args -join " ")) }'
New-Item -ItemType File -Force:$(-not (Test-Path $PROFILE)) $PROFILE -ErrorAction SilentlyContinue | Out-Null
if (-not (Select-String -Path $PROFILE -Pattern 'function vor ' -Quiet)) { Add-Content $PROFILE $functie }

Write-Host "Klaar op deze computer. Nog een keer: zet deze publieke sleutel op de Vor-machine,"
Write-Host "als gebruiker vor, in ~/.ssh/authorized_keys :"
Write-Host ""
Get-Content "$sleutel.pub"
Write-Host ""
Write-Host "Open daarna een nieuw PowerShell-venster en typ: vor"
Write-Host "Mag PowerShell geen profiel laden, dan eenmalig: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned"
