import hashlib
import json
import subprocess
import sys
import tarfile
import zipfile
import re
from pathlib import Path


def build_custom_peer(commit, directory):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid Custom source commit")
    source = Path("custom/core")
    subprocess.run(["git", "submodule", "update", "--init", "--", str(source)], check=True, stdout=sys.stderr)
    subprocess.run(["git", "-C", source, "fetch", "--depth=1", "origin", commit], check=True, stdout=sys.stderr)
    subprocess.run(["git", "-C", source, "checkout", "--detach", "FETCH_HEAD"], check=True, stdout=sys.stderr)
    if subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip() != commit:
        raise RuntimeError("Reference peer checkout differs from the tested upstream commit")
    subprocess.run(["git", "-C", source, "submodule", "update", "--init", "--recursive"], check=True, stdout=sys.stderr)
    info = json.loads(Path("app/src/main/jniLibs/x86_64/build-info.json").read_text(encoding="utf-8-sig"))
    compiler = info["rustToolchain"]
    if info["upstreamCommit"] != commit or not re.fullmatch(r"\d+\.\d+\.\d+", compiler):
        raise RuntimeError("Invalid Custom JNI build metadata")
    subprocess.run(["rustup", "toolchain", "install", compiler, "--profile", "minimal", "--no-self-update"],
                   check=True, stdout=sys.stderr)
    target = directory / "target"
    subprocess.run(["cargo", "+" + compiler, "build", "--locked", "--manifest-path", source / "Cargo.toml",
                    "-p", "easytier", "--bin", "easytier-core", "--target-dir", target,
                    "--config", "profile.dev.debug=0", "--config", "profile.dev.incremental=false"],
                   check=True, stdout=sys.stderr)
    return target / "debug/easytier-core"


channel, reference, commit = sys.argv[1:]
directory = Path(".ci-peer").resolve()
directory.mkdir(exist_ok=True)
download = directory / "upstream.archive"
if channel == "custom":
    repository = "repos/225284228a-droid/EasyTier-Custom"
    metadata = json.loads(subprocess.check_output(["gh", "api", f"{repository}/actions/runs/{reference}/artifacts"]))
    artifact = next((item for item in metadata["artifacts"] if item["name"] == "easytier-linux-x86_64.tar.gz" and not item["expired"]), None)
    if artifact is None:
        print(f"Custom reference artifact unavailable, building {commit}", file=sys.stderr)
        print(build_custom_peer(commit, directory))
        sys.exit(0)
    with download.open("wb") as output:
        subprocess.run(["gh", "api", f"{repository}/actions/artifacts/{artifact['id']}/zip"], stdout=output, check=True)
else:
    repository = "repos/EasyTier/EasyTier"
    release = json.loads(subprocess.check_output(["gh", "api", f"{repository}/releases/tags/{reference}"]))
    if channel == "stable":
        source = json.loads(subprocess.check_output(["gh", "api", f"{repository}/commits/{reference}"]))
        actual_commit = source["sha"]
    else:
        match = re.search(r"Commit:\s*\[?([0-9a-f]{40})", release["body"])
        actual_commit = match.group(1) if match else release["target_commitish"]
    if actual_commit != commit:
        raise RuntimeError("Official reference release changed during the build")
    artifact = next(item for item in release["assets"] if re.fullmatch(r"easytier-linux-x86_64-.*\.zip", item["name"]))
    subprocess.run(["curl", "--fail", "--location", "--retry", "3", "--max-time", "180", "--silent", "--show-error", "--output", str(download), artifact["browser_download_url"]], check=True)
with download.open("rb") as stream:
    digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
if artifact.get("digest") and digest != artifact["digest"]:
    raise RuntimeError("Upstream artifact digest mismatch")

if zipfile.is_zipfile(download):
    with zipfile.ZipFile(download) as archive:
        for member in archive.infolist():
            if not (directory / member.filename).resolve().is_relative_to(directory):
                raise RuntimeError("Invalid upstream ZIP path")
        archive.extractall(directory)
    nested = list(directory.rglob("*.tar.gz"))
    if nested:
        with tarfile.open(nested[0]) as archive:
            archive.extractall(directory, filter="data")
else:
    with tarfile.open(download) as archive:
        archive.extractall(directory, filter="data")

peer = next(directory.rglob("easytier-core"))
if channel == "custom" and commit not in (peer.parent / "COMMIT.txt").read_text():
    raise RuntimeError("Reference peer source commit mismatch")
checksum_file = peer.parent / "SHA256SUMS"
for row in checksum_file.read_text().splitlines() if checksum_file.exists() else []:
    expected, name = row.split(maxsplit=1)
    path = (peer.parent / name.lstrip("*").removeprefix("./")).resolve()
    if not path.is_relative_to(directory):
        raise RuntimeError("Invalid checksum file path")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise RuntimeError("Reference peer file checksum mismatch")
peer.chmod(0o755)
print(peer)
