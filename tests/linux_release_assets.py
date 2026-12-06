#!/usr/bin/env python3
"""Prepare and verify immutable Linux RC assets from exact Ubuntu CI artifacts."""
from __future__ import annotations
import argparse, csv, hashlib, json, shutil, tarfile, zipfile
from pathlib import Path, PurePosixPath

def sha(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def unique(root: Path, name: str) -> Path:
    found=[p for p in root.rglob(name) if p.is_file()]
    if len(found)!=1: raise RuntimeError(f"Expected one {name} under {root}, found {len(found)}")
    return found[0]

def catalog(data: bytes):
    rows=[]
    for row in csv.reader((x for x in data.decode("utf-8").splitlines()
                           if x.strip() and not x.lstrip().startswith("#")),delimiter="\t"):
        if len(row)!=13: raise RuntimeError(f"Malformed course row: {row!r}")
        rows.append((row[0],1 if row[8]=="exact_stdout" else int(row[11])))
    if len(rows)!=25 or len({x[0] for x in rows})!=25 or sum(x[1] for x in rows)!=617:
        raise RuntimeError("Frozen course catalog must contain 25 unique tasks / 617 contracts")
    return rows

def tar_member(tar, suffix):
    matches=[m for m in tar.getmembers() if m.isfile() and m.name.endswith(suffix)]
    if len(matches)!=1: raise RuntimeError(f"Expected one tar member ending {suffix}, got {len(matches)}")
    stream=tar.extractfile(matches[0])
    if stream is None: raise RuntimeError(f"Cannot read tar member {matches[0].name}")
    return matches[0],stream.read()

def verify_tar(path: Path, ubuntu: str, source: str):
    with tarfile.open(path,"r:gz") as tar:
        members=tar.getmembers()
        names=[m.name for m in members]
        if len(names)!=len(set(names)): raise RuntimeError(f"Duplicate tar member in {path.name}")
        for name in names:
            p=PurePosixPath(name)
            if p.is_absolute() or ".." in p.parts: raise RuntimeError(f"Unsafe tar path {name}")
        root=names[0].split("/",1)[0]
        def exact(name):
            found=[m for m in members if m.isfile() and m.name==f"{root}/{name}"]
            if len(found)!=1: raise RuntimeError(f"{path.name} missing {name}")
            return found[0]
        for name in ("cppapplab","start-web-workbench","bin/cppapplab.bin"):
            if not exact(name).mode & 0o111: raise RuntimeError(f"{name} is not executable")
        build=tar.extractfile(exact("BUILD-INFO.txt")).read().decode()
        if f"Source commit: {source}" not in build or f"Ubuntu {ubuntu} LTS x86_64" not in build:
            raise RuntimeError(f"Build metadata mismatch in {path.name}")
        _,course_data=tar_member(tar,f"{root}/course/tasks.tsv")
        tasks=catalog(course_data)
        task_contracts=dict(tasks)
        for name in ("README.md","course/LEARNING_GUIDE_ZH.md","web/server/cppapplab_web.py",
                     "web/ui/index.html","labs/w9/http-fuzzing/learner/src/admission_invariants.cpp"):
            exact(name)
        unpacked=0
        for member in members:
            if member.isfile():
                stream=tar.extractfile(member)
                while chunk:=stream.read(1024*1024): unpacked+=len(chunk)
        return {"ubuntu":ubuntu,"archive":path.name,"bytes":path.stat().st_size,
                "sha256":sha(path),"members":len(members),"unpacked_bytes":unpacked,
                "formal_tasks":len(tasks),"formal_contracts":sum(x[1] for x in tasks),
                "task_contracts":task_contracts,
                "prebuilt_cli":True,"browser_workbench":True}

def load(root: Path, ubuntu: str, source: str):
    manifest_path=unique(root,"package-manifest.json")
    manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("source_commit")!=source or manifest.get("version")!="0.1.0":
        raise RuntimeError(f"Package manifest source/version mismatch for Ubuntu {ubuntu}")
    if manifest.get("target")!=f"Ubuntu {ubuntu} LTS x86_64":
        raise RuntimeError(f"Package target mismatch for Ubuntu {ubuntu}")
    packages=manifest["packages"]; learner=packages["learner"]; src=packages["source"]
    if not all(learner.get(k) for k in ("prebuilt_cli","includes_web_workbench",
                                         "includes_course_fixtures","includes_reference_baselines")):
        raise RuntimeError("Learner package manifest lacks required capabilities")
    sums={}
    for line in unique(root,"SHA256SUMS").read_text(encoding="ascii").splitlines():
        value,name=line.split("  ",1)
        if name in sums: raise RuntimeError(f"Duplicate checksum entry {name}")
        sums[name]=value
    expected={learner["file"],src["file"],"package-manifest.json"}
    if set(sums)!=expected: raise RuntimeError(f"Unexpected package checksum inventory: {set(sums)}")
    for name,value in sums.items():
        if sha(unique(root,name))!=value: raise RuntimeError(f"Checksum mismatch: {name}")
    learner_path=unique(root,learner["file"]); source_path=unique(root,src["file"])
    if sha(learner_path)!=learner["sha256"] or sha(source_path)!=src["sha256"]:
        raise RuntimeError(f"Manifest checksum mismatch for Ubuntu {ubuntu}")
    evidence=unique(root,"linux-25-task-acceptance.json")
    result=json.loads(evidence.read_text(encoding="utf-8"))
    if (result.get("status")!="PASS" or result.get("source_commit")!=source
        or result.get("package_sha256")!=learner["sha256"] or result.get("formal_tasks")!=25
        or result.get("passed_tasks")!=25 or result.get("formal_contracts")!=617
        or result.get("passed_contracts")!=617 or result.get("reference_passes")!=25
        or result.get("starter_passes",0)+result.get("starter_failures",0)!=25):
        raise RuntimeError(f"Formal acceptance evidence failed for Ubuntu {ubuntu}")
    summary=verify_tar(learner_path,ubuntu,source)
    expected=summary["task_contracts"]
    task_results=result.get("tasks",[])
    actual={item.get("task_id"):item.get("expected_contracts") for item in task_results}
    if len(task_results)!=25 or actual!=expected:
        raise RuntimeError(f"Per-task catalog mismatch for Ubuntu {ubuntu}")
    for item in task_results:
        count=expected[item["task_id"]]
        if (item.get("reference")!="PASS" or item.get("passed_contracts")!=count
            or item.get("reported_contracts")!=count or item.get("starter") not in ("PASS","FAIL")
            or not 0<=item.get("starter_passed_contracts",-1)<=count):
            raise RuntimeError(f"Per-task contract mismatch: Ubuntu {ubuntu} {item.get('task_id')}")
    if len(list((evidence.parent/"task-logs").glob("*/reference-check.log")))!=25:
        raise RuntimeError(f"Missing per-task logs for Ubuntu {ubuntu}")
    return {"ubuntu":ubuntu,"root":root,"manifest":manifest,"learner":learner_path,
            "source":source_path,"evidence":evidence,"evidence_dir":evidence.parent,
            "result":result,"summary":summary}

def verify(root: Path, source: str, tag: str):
    root=root.resolve(strict=True)
    manifest=json.loads((root/"RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
    if (manifest.get("source_commit")!=source or manifest.get("release_tag")!=tag
        or manifest.get("release_type")!="prerelease" or manifest.get("stable") is not False):
        raise RuntimeError("Release manifest identity/stability mismatch")
    expected=set(manifest["assets"])|{"RELEASE_MANIFEST.json","SHA256SUMS.txt"}
    actual={p.name for p in root.iterdir() if p.is_file()}
    if actual!=expected: raise RuntimeError(f"Release inventory mismatch: {actual ^ expected}")
    sums={}
    for line in (root/"SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
        value,name=line.split("  ",1)
        if name in sums: raise RuntimeError(f"Duplicate release checksum {name}")
        sums[name]=value
    if set(sums)!=expected-{"SHA256SUMS.txt"}: raise RuntimeError("SHA256SUMS inventory mismatch")
    for name,value in sums.items():
        if sha(root/name)!=value: raise RuntimeError(f"Release SHA-256 mismatch: {name}")
    for name,item in manifest["assets"].items():
        if item["bytes"]!=(root/name).stat().st_size or item["sha256"]!=sums[name]:
            raise RuntimeError(f"Manifest asset mismatch: {name}")
    for ubuntu in ("22.04","24.04"):
        acceptance=json.loads((root/f"COURSE_ACCEPTANCE_UBUNTU_{ubuntu}.json").read_text())
        if (acceptance["status"]!="PASS" or acceptance["source_commit"]!=source
            or acceptance["formal_tasks"]!=25 or acceptance["passed_tasks"]!=25
            or acceptance["formal_contracts"]!=617 or acceptance["passed_contracts"]!=617
            or acceptance["reference_passes"]!=25):
            raise RuntimeError(f"Acceptance record mismatch: Ubuntu {ubuntu}")
        key=f"ubuntu_{ubuntu.replace('.','_')}"; item=manifest["packages"][key]
        package=root/item["archive"]
        if sha(package)!=item["sha256"] or package.stat().st_size!=item["bytes"]:
            raise RuntimeError(f"Learner package mismatch: Ubuntu {ubuntu}")
        summary=verify_tar(package,ubuntu,source)
        actual={task.get("task_id"):task.get("expected_contracts") for task in acceptance.get("tasks",[])}
        if (acceptance.get("package_sha256")!=item["sha256"] or len(acceptance.get("tasks",[]))!=25
            or actual!=summary["task_contracts"]):
            raise RuntimeError(f"Per-task release evidence mismatch for Ubuntu {ubuntu}")
        for task in acceptance["tasks"]:
            count=summary["task_contracts"][task["task_id"]]
            if task.get("reference")!="PASS" or task.get("passed_contracts")!=count or task.get("reported_contracts")!=count:
                raise RuntimeError(f"Released task contract mismatch: Ubuntu {ubuntu} {task['task_id']}")
    with tarfile.open(root/manifest["packages"]["source"]["file"],"r:gz") as tar:
        tar_member(tar,"/course/tasks.tsv")
    with zipfile.ZipFile(root/"VERIFICATION_EVIDENCE.zip") as archive:
        if archive.testzip() is not None: raise RuntimeError("Evidence ZIP CRC failed")
    print(f"[PASS] Linux release: {len(expected)} assets; Ubuntu 22.04/24.04 each 25/25 tasks and 617/617 contracts.")

def prepare(args):
    out=args.output.resolve()
    if out.exists(): shutil.rmtree(out)
    out.mkdir(parents=True)
    a22=load(args.ubuntu22.resolve(),"22.04",args.source_sha)
    a24=load(args.ubuntu24.resolve(),"24.04",args.source_sha)
    if sha(a22["source"])!=sha(a24["source"]): raise RuntimeError("Ubuntu source archives differ")
    copied={}
    for item in (a22,a24):
        u=item["ubuntu"]
        for name,src in (
            (item["learner"].name,item["learner"]),
            (f"COURSE_ACCEPTANCE_UBUNTU_{u}.json",item["evidence"]),
            (f"PACKAGE_MANIFEST_UBUNTU_{u}.json",unique(item["root"],"package-manifest.json"))):
            dest=out/name; shutil.copyfile(src,dest); copied[name]=dest
        with tarfile.open(item["learner"],"r:gz") as tar:
            root=tar.getmembers()[0].name.split("/",1)[0]
            _,readme=tar_member(tar,f"{root}/README.md")
        name=f"LINUX_INSTALL_UBUNTU_{u}.md"; dest=out/name
        dest.write_bytes(readme); copied[name]=dest
    source_name=a22["source"].name; source_dest=out/source_name
    shutil.copyfile(a22["source"],source_dest); copied[source_name]=source_dest
    evidence=out/"VERIFICATION_EVIDENCE.zip"
    with zipfile.ZipFile(evidence,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for item in (a22,a24):
            prefix=f"ubuntu-{item['ubuntu']}/"
            for path in sorted(item["evidence_dir"].rglob("*")):
                if path.is_file(): archive.write(path,prefix+path.relative_to(item["evidence_dir"]).as_posix())
    copied[evidence.name]=evidence
    assets={name:{"bytes":path.stat().st_size,"sha256":sha(path)} for name,path in sorted(copied.items())}
    manifest={
      "schema_version":1,"project":"CppAppLab","version":"0.1.0","release_tag":args.tag,
      "release_type":"prerelease","stable":False,"source_commit":args.source_sha,
      "platform":"Linux x86_64","supported_targets":["Ubuntu 22.04 LTS x86_64","Ubuntu 24.04 LTS x86_64"],
      "formal_course_catalog":{"tasks":25,"contracts":617,"weeks":"W1-W9"},
      "acceptance":{
        "ubuntu_22_04":{"tasks":25,"contracts":617,"starter_pass":a22["result"]["starter_passes"],"starter_fail":a22["result"]["starter_failures"]},
        "ubuntu_24_04":{"tasks":25,"contracts":617,"starter_pass":a24["result"]["starter_passes"],"starter_fail":a24["result"]["starter_failures"]}},
      "packages":{"ubuntu_22_04":a22["summary"],"ubuntu_24_04":a24["summary"],
        "source":{"file":source_name,"bytes":source_dest.stat().st_size,"sha256":sha(source_dest)}},
      "assets":assets,"stable_boundary":"Prerelease only; ordinary-user desktop and human-learning validation remain separate."
    }
    (out/"RELEASE_MANIFEST.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    sums=[f"{sha(p)}  {p.name}" for p in sorted(out.iterdir()) if p.is_file() and p.name!="SHA256SUMS.txt"]
    (out/"SHA256SUMS.txt").write_text("\n".join(sums)+"\n",encoding="ascii")
    verify(out,args.source_sha,args.tag)
    print(f"[PASS] Prepared {len(list(out.iterdir()))} Linux RC assets.")

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("prepare")
    p.add_argument("--ubuntu22",type=Path,required=True); p.add_argument("--ubuntu24",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True); p.add_argument("--source-sha",required=True); p.add_argument("--tag",required=True)
    v=sub.add_parser("verify")
    v.add_argument("--assets",type=Path,required=True); v.add_argument("--source-sha",required=True); v.add_argument("--tag",required=True)
    args=parser.parse_args()
    prepare(args) if args.command=="prepare" else verify(args.assets,args.source_sha,args.tag)
if __name__=="__main__": main()
