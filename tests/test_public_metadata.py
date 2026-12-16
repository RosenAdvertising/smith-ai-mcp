"""Check version, environment and client setup parity without starting a server."""

import json
import re
import shlex
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 uses pytest's TOML dependency.
    import tomli as tomllib

from smith_ai_mcp import __version__
from smith_ai_mcp.server import mcp

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
    "project"
]


def test_manifest_matches_lock_runtime_and_registry():
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    registry = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    (package,) = registry["packages"]
    assert package["identifier"] == PROJECT["name"] == "smith-ai-mcp"
    assert registry["name"] == "io.github.rosenadvertising/" + PROJECT["name"]
    assert package["transport"] == {"type": "stdio"}
    (local,) = [p for p in lock["package"] if p["name"] == PROJECT["name"]]
    assert local["version"] == PROJECT["version"] == __version__ == mcp.version
    assert registry["version"] == package["version"] == mcp.version
    requirements = local["metadata"]["requires-dist"]
    assert sorted(r["name"] + r["specifier"] for r in requirements) == sorted(
        PROJECT["dependencies"]
    )
    sample = (ROOT / ".env.example").read_text(encoding="utf-8")
    settings = {v["name"]: v for v in package["environmentVariables"]}
    assert settings["SMITH_API_KEY"]["isSecret"]
    assert settings["SMITH_API_KEY"]["isRequired"]
    assert settings.keys() == set(re.findall(r"^(\w+)=", sample, re.MULTILINE))
    assert settings.keys() == set(
        re.findall(
            r"^\| `([A-Z_]+)` +\|", README.split("## Connect a client")[0], re.MULTILINE
        )
    )


def test_client_configs_run_the_same_stdio_entry_point():
    section = README.split("## Connect a client\n")[1].split("## Verify\n")[0]
    blocks = re.findall(r"```(\w+)\n(.*?)\n```", section, re.DOTALL)
    assert [language for language, _ in blocks] == ["json", "bash", "json", "toml"]
    expected = [
        "uv",
        "run",
        "--locked",
        "--directory",
        "/absolute/path/to/smith-ai-mcp",
        "smith-ai-mcp",
    ]
    assert PROJECT["scripts"][expected[-1]] == "smith_ai_mcp.server:main"
    for language, block in blocks:
        if language == "bash":
            command = shlex.split(block)
            assert command[:3] == ["claude", "mcp", "add"]
            assert command[command.index("--") + 1 :] == expected
        else:
            if language == "json":
                settings = json.loads(block)["mcpServers"]["smith-ai"]
            else:
                settings = tomllib.loads(block)["mcp_servers"]["smith-ai"]
            assert [settings["command"], *settings["args"]] == expected
