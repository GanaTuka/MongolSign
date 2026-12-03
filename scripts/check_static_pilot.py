"""Retrospective preview check using local А recordings and other publisher-labeled photos."""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import storage, template_store
from src.templates import decision, rank
from src.vision import detect
from src.pilot import PREFIX


def run(folder):
    templates=[t for t in template_store.enabled() if t["asset"] and t["asset"].startswith(PREFIX) and t["label"] in "АМТШ"]
    if len(templates)!=4:raise ValueError("Install and enable the four historical static reference prototypes.")
    records=defaultdict(list)
    with storage.db() as c:
        for r in c.execute("SELECT recording_id,original FROM frames WHERE label='А' ORDER BY recording_id,frame_index"):
            records[r["recording_id"]].append(json.loads(r["original"]))
    if len(records)<2:raise ValueError("At least two separate А recordings are required.")
    calibration=max(records,key=lambda k:len(records[k]))
    def check(hands):
        start=perf_counter()
        result=decision(rank([{"t":0,"hands":hands}],templates,instant=True))
        return dict(**result,match_ms=(perf_counter()-start)*1000)
    cases=[dict(source=k,truth="А",split="calibration" if k==calibration else "comparison",
                frames=[check(h) for h in hands]) for k,hands in records.items()]
    for label in "БГЖИНПРСУХҮ":
        file=folder/(label+".JPG")
        cases.append(dict(source=file.name,digest=template_store.file_hash(file),truth="unknown",
                          split="calibration" if label in "БГЖ" else "comparison",frames=[check(detect(file.read_bytes()))]))
    known,unknown=[],[]
    for case in cases:
        target=case["truth"]
        if case["split"]=="calibration":
            vals=[s["score"] for f in case["frames"] for s in f["scores"] if s["label"]=="А"]
            (known if target=="А" else unknown).extend(vals)
    return dict(scope="static single-frame preview; same-session positives, separate recordings; retrospective",
                midpoint=(median(known)+max(unknown))/2,cases=cases)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("upstream_alphabet_folder",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_text(json.dumps(run(args.upstream_alphabet_folder),ensure_ascii=False,indent=2))
