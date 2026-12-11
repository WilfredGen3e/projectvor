# Puts the command `vor` in PowerShell on your Windows computer. Run once:
#   powershell -ExecutionPolicy Bypass -File vor.ps1 -Address <ip address of the Vör machine>
param([Parameter(Mandatory)][string]$Address)

$ssh = "$HOME\.ssh"
$key = "$ssh\vor_key"
New-Item -ItemType Directory -Force $ssh | Out-Null

if (-not (Test-Path $key)) { ssh-keygen -q -t ed25519 -f $key -N '""' }

if (-not (Select-String -Path "$ssh\config" -Pattern '^Host vor$' -Quiet -ErrorAction SilentlyContinue)) {
    Add-Content "$ssh\config" "`nHost vor`n  HostName $Address`n  User vor`n  IdentityFile ~/.ssh/vor_key"
}

$function = 'function vor { ssh -t -o LogLevel=ERROR vor (".local/bin/vor chat " + ($args -join " ")) }'
New-Item -ItemType File -Force:$(-not (Test-Path $PROFILE)) $PROFILE -ErrorAction SilentlyContinue | Out-Null
if (-not (Select-String -Path $PROFILE -Pattern 'function vor ' -Quiet)) { Add-Content $PROFILE $function }

Write-Host "Done on this computer. One more thing: put this public key on the Vör machine,"
Write-Host "as user vor, in ~/.ssh/authorized_keys :"
Write-Host ""
Get-Content "$key.pub"
Write-Host ""
Write-Host "Then open a new PowerShell window and type: vor"
Write-Host "If PowerShell may not load a profile, once: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned"
