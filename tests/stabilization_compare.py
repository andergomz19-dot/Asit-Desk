"""Reproducible baseline/candidate comparison, isolated GitHub Actions only."""
import json, os, shutil, statistics, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE="2aea70704f28b1e9baf3eb80cba798dceaa91dcd"
def main():
    if os.getenv("GITHUB_ACTIONS")!="true":raise SystemExit("CI only")
    # Restore every modified implementation file to isolate the full optimization.
    # Baseline snapshots are retained as git objects; fetch the exact ancestor if shallow.
    subprocess.run(["git","fetch","--depth=1","origin",BASE],cwd=ROOT,check=True)
    with tempfile.TemporaryDirectory() as temp:
        base=Path(temp)/"baseline"
        shutil.copytree(ROOT,base,ignore=shutil.ignore_patterns(".git","__pycache__","screenshots"))
        for name in ("desk.py","sla_catalog.py","iam_catalogs.py","routing_policy.py"):
            (base/name).write_bytes(subprocess.check_output(["git","show",BASE+":"+name],cwd=ROOT))
        measurements={}
        for name,path in (("baseline",base),("candidate",ROOT)):
            env=dict(os.environ,ASIT_LOAD_VARIANT=name)
            run=subprocess.run([sys.executable,str(path/"tests/stabilization_load.py")],cwd=path,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            print(run.stdout,flush=True);run.check_returncode()
            data=[json.loads(line[len("LOAD_RESULT "):]) for line in run.stdout.splitlines() if line.startswith("LOAD_RESULT ")]
            assert len(data)==9
            measurements[name]={str(n):round(statistics.median([x["per_route_p95"]["/incidencias"] for x in data if x["concurrency"]==n]),1) for n in (5,15,50)}
        print("LOAD_COMPARISON "+json.dumps(measurements,sort_keys=True),flush=True)
if __name__=="__main__":main()
