#!/usr/bin/env python3
"""Create a per-run private Kaggle dataset, run one notebook, and download outputs."""
from __future__ import annotations
import argparse,json,os,pathlib,subprocess,time

def run(cmd):
    print("+"," ".join(map(str,cmd)),flush=True)
    subprocess.run(list(map(str,cmd)),check=True)

def main():
    ap=argparse.ArgumentParser()
    for key in ("notebook","input-dir","output-dir","dataset-slug","kernel-slug","title"): ap.add_argument("--"+key,required=True)
    a=ap.parse_args(); user=os.environ["KAGGLE_USERNAME"]; root=pathlib.Path(a.input_dir)
    if not root.is_dir() or not any(root.iterdir()): raise SystemExit("Kaggle input directory is empty")
    (root/"dataset-metadata.json").write_text(json.dumps({"title":a.title+" input","id":f"{user}/{a.dataset_slug}","licenses":[{"name":"other"}],"isPrivate":True}),encoding="utf-8")
    dataset=f"{user}/{a.dataset_slug}"
    st=subprocess.run(["kaggle","datasets","status",dataset],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    if st.returncode==0: run(["kaggle","datasets","version","-p",root,"-m",a.title+" input refresh","--dir-mode","zip"])
    else: run(["kaggle","datasets","create","-p",root,"-r","zip"])
    # Dataset creation/versioning can return before the files are visible to kernel push.
    expected_files={p.name for p in root.iterdir() if p.is_file() and p.name!="dataset-metadata.json"}
    for attempt in range(1,31):
        ds=subprocess.run(["kaggle","datasets","files",dataset],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        visible=ds.stdout.lower()
        if ds.returncode==0 and all(name.lower() in visible for name in expected_files):
            print("KAGGLE_DATASET_READY",dataset,flush=True)
            break
        print(f"KAGGLE_DATASET_WAIT {attempt}/30: {ds.stdout.strip()}",flush=True)
        time.sleep(10)
    else:
        raise SystemExit("Kaggle dataset did not become visible with all uploaded input files")
    import shutil
    kd=pathlib.Path("kaggle-kernel"); kd.mkdir(exist_ok=True); shutil.copy2(a.notebook,kd/"notebook.ipynb")
    meta={"id":f"{user}/{a.kernel_slug}","title":a.title,"code_file":"notebook.ipynb","language":"python","kernel_type":"notebook","is_private":True,"enable_gpu":True,"enable_internet":True,"dataset_sources":[dataset],"competition_sources":[],"kernel_sources":[]}
    (kd/"kernel-metadata.json").write_text(json.dumps(meta),encoding="utf-8")
    kernel=f"{user}/{a.kernel_slug}"
    pushed=subprocess.run(["kaggle","kernels","push","-p",kd],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    print(pushed.stdout,flush=True)
    if pushed.returncode:
        st=subprocess.run(["kaggle","kernels","status",kernel],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        print(st.stdout,flush=True)
        if st.returncode or not any(x in st.stdout.upper() for x in ("QUEUED","RUNNING")): raise SystemExit(pushed.returncode)
    for attempt in range(1,361):
        st=subprocess.run(["kaggle","kernels","status",kernel],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        val=st.stdout.strip(); upper=val.upper(); print(f"KAGGLE_STATUS {attempt}/360: {val}",flush=True)
        if "COMPLETE" in upper: break
        if any(x in upper for x in ("ERROR","CANCEL")):
            subprocess.run(["kaggle","kernels","logs",kernel],check=False); raise SystemExit("Kaggle kernel failed: "+val)
        if attempt%5==0: subprocess.run(["kaggle","kernels","logs",kernel],check=False)
        time.sleep(60)
    else:
        subprocess.run(["kaggle","kernels","logs",kernel],check=False); raise SystemExit("Kaggle kernel exceeded six-hour window")
    out=pathlib.Path(a.output_dir); out.mkdir(parents=True,exist_ok=True); run(["kaggle","kernels","output",kernel,"-p",out])
    if not any(p.is_file() for p in out.rglob("*")): raise SystemExit("Kaggle output is empty")
if __name__=="__main__": main()
