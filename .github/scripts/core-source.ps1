function Get-CoreWorkspace([string]$Channel) {
    if ($Channel -eq 'stable') { return '.' }
    return $Channel
}

function Set-CoreSource([string]$Source, [string]$UpstreamRef) {
    if ($UpstreamRef) {
        if ($UpstreamRef.StartsWith('-') -or $UpstreamRef -notmatch '^[A-Za-z0-9._/-]+$') {
            throw 'Invalid upstream reference'
        }
        & git -C $Source fetch --depth=1 origin $UpstreamRef | Out-Host
        if ($LASTEXITCODE) { throw 'Upstream fetch failed' }
        & git -C $Source checkout --detach FETCH_HEAD | Out-Host
        if ($LASTEXITCODE) { throw 'Upstream checkout failed' }
        & git -C $Source submodule update --init --recursive | Out-Host
        if ($LASTEXITCODE) { throw 'Upstream submodules failed' }
    }
    $commit = (& git -C $Source rev-parse HEAD).Trim()
    if ($LASTEXITCODE -or $commit -notmatch '^[0-9a-f]{40}$') { throw 'Cannot identify upstream source' }
    return $commit
}

function Get-CoreAdapterRevision([string]$Channel, [string]$Commit = 'HEAD') {
    $paths = switch ($Channel) {
        stable { @('native', 'Cargo.toml', 'Cargo.lock', 'rust-toolchain.toml') }
        nightly { @('nightly/native', 'nightly/Cargo.toml', 'nightly/Cargo.lock', 'nightly/rust-toolchain.toml') }
        custom { @('nightly/native', 'custom/native', 'custom/Cargo.toml', 'custom/Cargo.lock', 'custom/rust-toolchain.toml') }
        default { throw 'Unknown core channel' }
    }
    $paths += 'build-native.ps1', '.github/scripts/resolve-core-lock.py'
    $references = $paths | ForEach-Object { "${Commit}:$_" }
    $trees = & git rev-parse @references
    if ($LASTEXITCODE) { throw 'Cannot identify adapter revision' }
    return [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($trees -join "`n"))).ToLowerInvariant()
}
