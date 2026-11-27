param(
  [Parameter(Mandatory=$true)][string]$Server,
  [Parameter(Mandatory=$true)][string]$Code,
  [switch]$AcceptDisclosure
)

$ErrorActionPreference = "Stop"
$Server = $Server.TrimEnd("/")

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
if (-not $py) {
  Write-Error "未检测到 Python 3.10+，请先安装 Python 并勾选 Add to PATH。"
  exit 1
}

$tmp = Join-Path $env:TEMP ("workpulse-install-" + [guid]::NewGuid().ToString("N").Substring(0,8))
New-Item -ItemType Directory -Path $tmp | Out-Null

try {
  $zipPath = Join-Path $tmp "agent.zip"
  Write-Host "正在从 $Server/download/agent.zip 下载 WorkPulse Windows 客户端…"
  Invoke-WebRequest -Uri "$Server/download/agent.zip" -OutFile $zipPath -UseBasicParsing
  Expand-Archive -Path $zipPath -DestinationPath $tmp -Force

  $installer = Join-Path $tmp "agent\windows\install_win.py"
  $argsList = @($installer, "--server", $Server, "--code", $Code)
  if ($AcceptDisclosure) { $argsList += "--accept-disclosure" }

  & $py.Source @argsList
  Write-Host "`nWorkPulse Windows 员工端已配置开机自启并开始运行。"
} finally {
  Remove-Item -Path $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
