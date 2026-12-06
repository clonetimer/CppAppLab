"""Fail on duplicate YAML keys and invalid embedded github-script JavaScript."""
from pathlib import Path
import subprocess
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
path = Path(".github/workflows/publish-lean-prerelease.yml")
doc = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueLoader)
assert doc["on"]["workflow_run"]["branches"] == ["main"]
steps = doc["jobs"]["publish"]["steps"]
assert len({s["name"] for s in steps}) == len(steps)
assert len([s for s in steps if s.get("id") == "draft"]) == 1
for step in steps:
    if step.get("uses", "").startswith("actions/github-script@"):
        script = step["with"]["script"]
        subprocess.run(["node", "--check"], input="async function run() {\n" + script + "\n}\n",
                       text=True, check=True)
print("[PASS] Publish workflow YAML has unique keys and valid embedded JavaScript.")
