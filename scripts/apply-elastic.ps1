# Apply to the pinned v0.6.0 tree after its seven original patches.
param([Parameter(Mandatory)][string]$Source)
$ErrorActionPreference = 'Stop'
$patches = [ordered]@{
    'elastic-08-cuda-vmm.patch' = 'AB25050AB64B7F7964D4476E4DFD6148385CAD9B649ECD33B0237E83EF12C9F1'
    'elastic-09-kv-and-draft-storage.patch' = '4E0130D2AF5834BBCAB9057A0BB683CA9E23B737B2A79314E4800E1D910EF45B'
    'elastic-10-server-policy.patch' = 'B21CE8D74623733677CE947614C5395778750D010352A958D6692537D5A13847'
    'elastic-11-admission-and-accounting.patch' = '956CDE23E7B2CF3D9BF97C25685D9613D9C6DAA9EAE5C8F5EA760B268B8A7829'
}
if (!(Test-Path -LiteralPath (Join-Path $Source '.git'))) { throw 'Expected a standalone source worktree' }
$stamp = Join-Path $Source '.elastic-patches'
$signature = $patches.Values -join ':'
$files = foreach ($name in $patches.Keys) {
    $path = Join-Path (Split-Path -Parent $PSScriptRoot) "patches/elastic/$name"
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $patches[$name]) {
        throw "SHA-256 mismatch: $name"
    }
    $path
}
if (Test-Path -LiteralPath $stamp) {
    if ((Get-Content -LiteralPath $stamp -Raw).Trim() -ne $signature) {
        throw 'Elastic patch set changed. Use a fresh source tree.'
    }
    & git -C $Source apply --reverse --check --whitespace=nowarn $files[3]
    if ($LASTEXITCODE -or !(Test-Path -LiteralPath (Join-Path $Source 'ggml/src/ggml-cuda/glimmer-kv.cuh'))) {
        throw 'Incomplete Elastic tree. Use a fresh source tree.'
    }
    return
}
foreach ($file in $files) {
    & git -C $Source apply --whitespace=error $file
    if ($LASTEXITCODE) { throw "Failed to apply $file. Use a fresh v0.6.0 tree." }
}
Set-Content -LiteralPath $stamp -Value $signature -Encoding ASCII
