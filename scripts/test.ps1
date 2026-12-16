#!/usr/bin/env pwsh
# scripts/test.ps1 — Equivalent de `make test`

Set-Location "$PSScriptRoot\..\services\backend"
uv run pytest tests/ ../../packages/validation/tests/ -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Set-Location "$PSScriptRoot\..\services\voice"
uv run pytest tests/ -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "All tests passed."
