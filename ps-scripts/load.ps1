# load.ps1 — generate test traffic against OrderService.
# PowerShell Core (pwsh); runs on Windows, macOS, and Linux.
#   Usage:  pwsh load.ps1                 # ~200 requests, ~10% induced failures
#           pwsh load.ps1 -Count 500
param(
    [int]$Count = 200,
    [string]$Url = "http://localhost:5000/order"
)

1..$Count | ForEach-Object {
    try { Invoke-RestMethod -Uri $Url -TimeoutSec 5 | Out-Null } catch { }
    Start-Sleep -Milliseconds 100
}

Write-Host "Sent $Count requests to $Url"
