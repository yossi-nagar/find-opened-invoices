<#
.SYNOPSIS
  Puts a desktop icon that makes the open-invoices report from the inbox folder.

.DESCRIPTION
  Creates %APPDATA%\find-opened-invoices\settings.ini from the example (if it
  doesn't exist yet) and a desktop shortcut that runs
  python -m find_opened_invoices.inbox with it.

.EXAMPLE
  .\scripts\install_shortcut.ps1
#>
param(
    [string]$Name = "Open invoices report",
    [string]$Settings = "$env:APPDATA\find-opened-invoices\settings.ini"
)
$ErrorActionPreference = "Stop"

$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No virtual environment at $repo\.venv: create it and run 'pip install -e .' first." }

$created = $false
if (-not (Test-Path $Settings)) {
    New-Item -ItemType Directory -Force (Split-Path -Parent $Settings) | Out-Null
    Copy-Item (Join-Path $repo "examples\settings.example.ini") $Settings
    $created = $true
}

$desktop = [Environment]::GetFolderPath("Desktop")
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop "$Name.lnk"))
$link.TargetPath = $python
$link.Arguments = "-m find_opened_invoices.inbox --config `"$Settings`" --pause"
$link.WorkingDirectory = $repo
$icon = Join-Path $repo "assets\app.ico"  # redraw with: python scripts\make_icon.py
$link.IconLocation = if (Test-Path $icon) { "$icon,0" } else { "$env:SystemRoot\System32\shell32.dll,4" }
$link.Description = "Make the open-invoices report from the RTF files in the inbox folder and email it"
$link.Save()

Write-Host "Desktop icon '$Name' created."
Write-Host "Settings (folder, email addresses): $Settings"
if ($created) {
    Write-Host "Opening the settings file: fill in the folder and the email settings, then save."
    Start-Process notepad.exe $Settings
}
