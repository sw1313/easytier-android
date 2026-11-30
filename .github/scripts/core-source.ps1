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
        stable { @('native', 'Cargo.toml', 'Cargo.lock', 'build-native.ps1') }
        nightly { @('nightly/native', 'nightly/Cargo.toml', 'nightly/Cargo.lock', 'nightly/rust-toolchain.toml', 'build-native.ps1', '.github/scripts/resolve-nightly-lock.py') }
        custom { @('nightly/native', 'custom/native', 'custom/Cargo.toml', 'custom/Cargo.lock', 'build-native.ps1') }
        default { throw 'Unknown core channel' }
    }
    $references = $paths | ForEach-Object { "${Commit}:$_" }
    $trees = & git rev-parse @references
    if ($LASTEXITCODE) { throw 'Cannot identify adapter revision' }
    # The Nightly toolchain switch preserved the exact Stable/Custom Cargo invocation.
    # Keep their published revision for this specific build-script blob.
    if ($Channel -ne 'nightly' -and $trees[-1] -eq '9ed7211d2d623f71a407a62e82841e0bd2d57abd') {
        $trees[-1] = 'e46835b697f42710c461ad5f31ac45d71277a401'
    }
    return [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($trees -join "`n"))).ToLowerInvariant()
}
