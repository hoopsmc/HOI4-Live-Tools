"""Select the native readers for a draft or prepare one more for an existing release."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

# 22.04 keeps the glibc floor at 2.35. The recorder needs the macOS 15 SDK.
TARGETS = {
    "windows": ("windows-x86_64", "windows-latest", "Windows"),
    "macos": ("macos-arm64", "macos-15", "macOS"),
    "linux": ("linux-x86_64", "ubuntu-22.04", "Linux"),
}


def selection(request):
    if request not in ("windows", "windows-macos", "windows-linux", "all", "add-linux", "add-macos"):
        raise ValueError(f"Unknown native release selection {request!r}")
    selected = TARGETS if request == "all" else request.removeprefix("add-").split("-")
    matrix, pending = [], []
    for key, (platform, runner, name) in TARGETS.items():
        if key in selected:
            matrix.append({"os": runner, "platform": platform})
        else:
            pending.append(name)
    return {
        "matrix": json.dumps({"include": matrix}),
        "platforms": " ".join(row["platform"] for row in matrix),
        "pending": ("The " + " and ".join(pending) +
                    (" runtimes" if len(pending) > 1 else " runtime") + " will follow.") if pending else "",
    }


def verify_linux_reader(version, layout, report):
    """The same runtime version can be packaged for a different game executable."""
    identity = {key: layout[key] for key in ("system", "game_version", "build_id", "sha256")}
    builds = [b for b in report["builds"] if b["system"] == "linux"]
    if (report.get("runtime") != version or report.get("system") != "linux"
            or report.get("reader_build") != identity["build_id"] or len(builds) != 1
            or any(builds[0].get(k) != v for k, v in identity.items())):
        raise ValueError(f"Installed Linux reader does not match {version} and game build {identity['build_id']}")


def check_linux_install(version, layout, binary):
    """Exercise the installed MCP endpoint without attaching to a running game."""
    from install import McpProbe

    report = json.loads(subprocess.check_output([binary, "--supported-builds"], timeout=30))
    verify_linux_reader(version, layout, report)
    required = {"hoi4_overview", "hoi4_army", "hoi4_economy", "hoi4_flags", "hoi4_factories",
                "hoi4_focus_completed", "hoi4_research", "hoi4_events"}
    with tempfile.TemporaryDirectory() as run:
        probe = McpProbe([binary, "--connect", run])
        try:
            init = probe.request(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                                   "clientInfo": {"name": "release", "version": version}}, 30)
            if init["serverInfo"]["version"] != version:
                raise ValueError("Installed Linux MCP server version differs from the release")
            probe.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            names = {tool["name"] for tool in probe.request(2, "tools/list", {}, 30)["tools"]}
            if required - names:
                raise ValueError(f"Missing Linux reads: {sorted(required - names)}")
            for request_id, name in enumerate(sorted(required), 3):
                reply = probe.request(request_id, "tools/call", {"name": name, "arguments": {}}, 30)
                body = reply.get("structuredContent") or json.loads(reply["content"][0]["text"])
                if (reply.get("isError") is not True or set(body) != {"error"}
                        or body["error"].get("code") != "no_session" or not body["error"].get("message")):
                    raise ValueError(f"{name} must return only a no_session error before the game starts")
        finally:
            probe.close()


def add_reader(version, platform, published, addition):
    """Keep the original downloads and their hashes. Only the new archive and sums go to review."""
    import install

    readers = {f"hoi4-live-native-{version}-{target}.tar.gz" for target, _, _ in TARGETS.values()}
    name = f"hoi4-live-native-{version}-{platform}.tar.gz"
    if name not in readers or {p.name for p in addition.iterdir()} != {name}:
        raise ValueError(f"Expected only {name} in the new build")
    original = (published / install.SUMS_NAME).read_text(encoding="utf-8")
    sums = install.parse_sums(original)
    required = {f"hoi4-live-tools-{version}.zip", "install.py", "install.sh", "install.ps1",
                f"hoi4-live-native-{version}-windows-x86_64.tar.gz"}
    if name in sums or (published / name).exists():
        raise ValueError(f"The release already has {name}")
    if (len(sums) != len(original.splitlines()) or not required <= sums.keys() <= required | readers
            or {p.name for p in published.iterdir()} != set(sums) | {install.SUMS_NAME}):
        raise ValueError("The published files and checksum list do not match this release")
    for asset, expected in sums.items():
        if hashlib.sha256((published / asset).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Checksum mismatch for the published {asset}")
    digest = hashlib.sha256((addition / name).read_bytes()).hexdigest()
    with (addition / install.SUMS_NAME).open("x", encoding="utf-8", newline="\n") as out:
        out.write(original.rstrip("\n") + f"\n{digest}  {name}\n")


if __name__ == "__main__":
    if sys.argv[1] == "--add-reader":
        add_reader(sys.argv[2], sys.argv[3], Path("published"), Path("addition"))
    elif sys.argv[1] == "--verify-linux-reader":
        check_linux_install(sys.argv[2], json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")), sys.argv[4])
    else:
        for name, value in selection(sys.argv[1]).items():
            print(f"{name}={value}")
