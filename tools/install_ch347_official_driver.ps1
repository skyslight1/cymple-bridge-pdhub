param(
    [Parameter(Mandatory=$true)][string]$InfPath,
    [string]$OutputDir = "$PSScriptRoot\out"
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
& "$env:windir\System32\pnputil.exe" /add-driver $InfPath /install 2>&1 | Out-File -LiteralPath "$OutputDir\driver_install_output.txt" -Encoding utf8
$code = $LASTEXITCODE
@{exit_code=$code; completed=(Get-Date).ToString('o'); inf=$InfPath} | ConvertTo-Json | Set-Content -LiteralPath "$OutputDir\driver_install_result.json" -Encoding utf8
exit $code
