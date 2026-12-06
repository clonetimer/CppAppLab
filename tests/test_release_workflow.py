"""Validate both immutable prerelease workflows: YAML uniqueness and embedded JavaScript."""
from pathlib import Path
import subprocess
import sys
import yaml


class UniqueLoader(yaml.BaseLoader):
    pass


def unique_mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if key in result:
            raise ValueError(f"Duplicate YAML key {key!r} at line {key_node.start_mark.line + 1}")
        result[key] = loader.construct_object(value_node)
    return result


UniqueLoader.add_constructor("tag:yaml.org,2002:map", unique_mapping)
for filename, expected in (
    (".github/workflows/publish-lean-prerelease.yml", "CP7 Windows portable candidate"),
    (".github/workflows/publish-linux-prerelease.yml", "Linux 25-task learner package"),
):
    path = Path(filename)
    doc = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueLoader)
    assert doc["on"]["workflow_run"]["branches"] == ["main"]
    assert expected in doc["on"]["workflow_run"]["workflows"]
    steps = doc["jobs"]["publish"]["steps"]
    assert len({step["name"] for step in steps}) == len(steps)
    assert len([step for step in steps if step.get("id") == "draft"]) == 1
    for step in steps:
        if step.get("uses", "").startswith("actions/github-script@"):
            subprocess.run(["node", "--check"],
                           input="async function run() {\n" + step["with"]["script"] + "\n}\n",
                           text=True, check=True)
subprocess.run([sys.executable, "tests/linux_release_assets.py", "--help"], check=True,
               stdout=subprocess.DEVNULL)
print("[PASS] Windows and Linux prerelease workflow YAML/JavaScript syntax and release verifier.")
