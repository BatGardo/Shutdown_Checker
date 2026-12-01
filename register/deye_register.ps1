# Deye inverter registration for the Shutdown_Checker bot.
# Runs on any Windows PC, nothing to install (Windows PowerShell 5.1+).
#
# What it does:
#   1. Logs in to YOUR Deye Cloud account once (password and AppSecret are used for one request
#      and are never saved).
#   2. Gets an access token valid for about 60 days.
#   3. Lets you pick your inverter, shows its grid state and battery.
#   4. Prints the lines to send to the bot admin and copies them to the clipboard.
#
# The bot only READS grid on/off and battery level. It never changes inverter settings.
# Still, the token is a key to your Deye account for ~60 days: send it only to the admin you trust.
#
# Parameters are for automated tests only; normally just run "Deye register.bat".
param(
    [string]$BaseUrl,
    [string]$AppId,
    [string]$AppSecret,
    [string]$Login,
    [string]$Password,
    [int]$Pick = 0,
    [string]$Name,
    [string]$Group,
    [switch]$NoClipboard
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$DefaultBase = 'https://eu1-developer.deyecloud.com/v1.0'
$ReadOnly = @('/account/token', '/station/list', '/station/device', '/device/latest')

function Ask([string]$Prompt, [string]$Default) {
    $suffix = if ($Default) { " [$Default]" } else { '' }
    $v = Read-Host "$Prompt$suffix"
    if ([string]::IsNullOrWhiteSpace($v)) { return $Default }
    return $v.Trim()
}

function Sha256Hex([string]$Text) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Text))
    return -join ($bytes | ForEach-Object { $_.ToString('x2') })
}

function Deye([string]$Path, [hashtable]$Body, [string]$Token) {
    $clean = $Path.Split('?')[0]
    if ($ReadOnly -notcontains $clean) { throw "blocked: $clean is not a read-only endpoint" }
    $headers = @{}
    if ($Token) { $headers['Authorization'] = "Bearer $Token" }
    $json = $Body | ConvertTo-Json -Depth 5 -Compress
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
    $r = Invoke-RestMethod -Method Post -Uri ($script:Base + $Path) -Headers $headers `
        -ContentType 'application/json; charset=utf-8' -Body $bytes -TimeoutSec 30
    if (-not $r.success) { throw "$clean failed: $($r.msg) $($r.code)" }
    return $r
}

function Num($v) { $d = 0.0; if ([double]::TryParse([string]$v, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$d)) { return $d } return $null }

Write-Host 'Deye inverter registration for the Shutdown_Checker bot' -ForegroundColor Cyan
Write-Host 'You need: AppId and AppSecret from https://developer.deyecloud.com (sign in with your'
Write-Host 'Deye Cloud account, create an Application), and the login and password of that account.'
Write-Host 'The password and AppSecret are NOT saved anywhere.'
Write-Host ''

if (-not $BaseUrl) { $BaseUrl = Ask 'API base URL' $DefaultBase }
$script:Base = $BaseUrl.TrimEnd('/')
if (-not $AppId) { $AppId = Ask 'AppId' '' }
if (-not $AppSecret) { $AppSecret = Ask 'AppSecret' '' }
if (-not $Login) { $Login = Ask 'Deye Cloud login (email or username)' '' }
if (-not $Password) {
    $secure = Read-Host 'Deye Cloud password (not shown while typing)' -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $Password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

try {
    $loginKey = if ($Login -like '*@*') { 'email' } else { 'username' }
    $auth = Deye "/account/token?appId=$AppId" @{ appSecret = $AppSecret; $loginKey = $Login; password = (Sha256Hex $Password) } $null
} catch {
    Write-Host "`nLogin failed: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Check AppId, AppSecret, login and password. If they are right, your account may be on'
    Write-Host 'another Deye server: ask the admin which API base URL to use.'
    exit 1
}
$Password = $null; $AppSecret = $null
$token = $auth.accessToken
$expires = ''
$seconds = 0
if ([int]::TryParse([string]$auth.expiresIn, [ref]$seconds) -and $seconds -gt 0) {
    $expires = (Get-Date).AddSeconds($seconds).ToString('yyyy-MM-dd')
    Write-Host "`nToken received, valid until $expires." -ForegroundColor Green
} else {
    Write-Host "`nToken received (Deye did not say when it expires)." -ForegroundColor Green
}

$stations = @((Deye '/station/list' @{ page = 1; size = 50 } $token).stationList)
$ids = @($stations | ForEach-Object { if ($_.id) { $_.id } else { $_.stationId } })
if (-not $ids) { Write-Host 'No stations in this account.' -ForegroundColor Red; exit 1 }
$devices = @((Deye '/station/device' @{ page = 1; size = 100; stationIds = $ids } $token).deviceListItems)
$inverters = @($devices | Where-Object { "$($_.deviceType)".ToUpper() -eq 'INVERTER' })
if (-not $inverters) { Write-Host 'No inverter found in this account.' -ForegroundColor Red; exit 1 }
for ($i = 0; $i -lt $inverters.Count; $i++) { Write-Host ("  {0}. {1}  {2}" -f ($i + 1), $inverters[$i].deviceSn, $inverters[$i].productId) }
if ($Pick -lt 1) { $Pick = if ($inverters.Count -eq 1) { 1 } else { [int](Ask 'Inverter number' '1') } }
$sn = [string]$inverters[$Pick - 1].deviceSn

$latest = @((Deye '/device/latest' @{ deviceList = @($sn) } $token).deviceDataList)[0]
$volts = @(); $soc = $null
foreach ($item in @($latest.dataList)) {
    $k = "$($item.key)".ToLower()
    if ($k -like '*grid*' -and $k -like '*volt*') { $n = Num $item.value; if ($null -ne $n) { $volts += $n } }
    if ($null -eq $soc -and @('batterysoc', 'soc', 'bmssoc') -contains $k) { $n = Num $item.value; if ($null -ne $n -and $n -ge 0 -and $n -le 100) { $soc = $n } }
}
$grid = if ($volts.Count -eq 0) { 'unknown' } elseif (($volts | Measure-Object -Maximum).Maximum -ge 100) { 'ON' } else { 'OFF' }
$battery = if ($null -ne $soc) { "$soc%" } else { '?' }
Write-Host "`nInverter $sn : grid $grid, battery $battery" -ForegroundColor Cyan

if (-not $Name) { $Name = Ask 'Name to show in the bot (your name or address)' 'Home' }

Write-Host ''
Write-Host 'Your outage group (cherha): find it by your address at https://www.dtek-kem.com.ua/ua/shutdowns'
Write-Host 'The site shows it as "Cherha 33.1"; type just the number, for example 33.1'
while ($true) {
    if (-not $Group) { $Group = Ask 'Outage group' '' }
    $Group = "$Group".Trim().ToUpper().Replace('GPV', '').Replace(',', '.')
    if ($Group -match '^\d{1,2}\.\d$') { break }
    Write-Host 'The group looks like 33.1 or 2.2 (number, dot, 1 or 2). Try again.' -ForegroundColor Red
    $Group = ''
}

$block = @(
    "DEYE_N_NAME=$Name",
    "DEYE_N_GROUP=$Group",
    "DEYE_N_TOKEN=$token",
    "DEYE_N_DEVICE_SN=$sn",
    "DEYE_N_TOKEN_EXPIRES=$expires",
    "DEYE_N_BASE_URL=$($script:Base)",
    "DEYE_N_OWNER_CHAT=<your chat id: send /myid to the bot>"
) -join "`r`n"

Write-Host "`n=== Send these lines to the bot admin (private message) ===" -ForegroundColor Yellow
Write-Host $block
Write-Host '=========================================================' -ForegroundColor Yellow
if (-not $NoClipboard) {
    try { Set-Clipboard -Value $block; Write-Host 'Copied to the clipboard: paste it into the chat with the admin.' -ForegroundColor Green }
    catch { Write-Host 'Could not copy to the clipboard; select the lines above and copy them.' }
}
Write-Host ''
Write-Host 'Also send the bot /myid and add that number instead of <your chat id...>, or tell the admin'
Write-Host 'which channel should get your alerts. Run this again before the token expires.'
