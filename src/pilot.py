"""Install reviewed alphabet references from hash-checked local media."""
from io import BytesIO
from pathlib import Path
import argparse
import json
from urllib.parse import quote
from PIL import Image, ImageSequence
from . import storage, template_store
from .vision import ROOT, detect

FILES=("А.JPG","М.JPG","Т.JPG","Ш.JPG","З.gif")
PREFIX="/references/pilot/"
UPSTREAM="https://github.com/tortuvshin/sign-android/blob/9da2e73c1041465551a06813f6ee9435b1ceea38/app/src/main/assets/catAlphabet/"


def enroll(filename,ident=None):
    card=template_store.ALPHABET.get(Path(filename).stem,{})
    if filename!=card.get("reference_file"):raise ValueError("Лавлах файл олдсонгүй.")
    path=ROOT/"assets/references/pilot"/filename
    if template_store.file_hash(path)!=card["sha256"]:raise ValueError("Reference SHA-256 mismatch")
    motion=filename.endswith(".gif")
    frames=[];periods=[];elapsed=0.
    with Image.open(path) as im:
        for f in ImageSequence.Iterator(im):
            buf=BytesIO()
            f.convert("RGB").save(buf,format="JPEG",quality=95)
            frames.append(dict(t=elapsed,hands=detect(buf.getvalue() if motion else path.read_bytes())))
            period=f.info.get("duration",0)/1000
            periods.append(period);elapsed+=period
    meta=dict(label=path.stem,kind="dynamic" if motion else "static",hands=card["hands"],
              asset=PREFIX+filename,format="timed-animation" if motion else "photograph",
              source=UPSTREAM+quote(filename),license="GPL-3.0, see /references/pilot/LICENSE",
              digest=template_store.file_hash(path),status="enabled",start=0,end=elapsed,
              review="Publisher-labeled educational reference; hand count and pose/sequence visually checked.",
              reviewed=storage.now(),signer="")
    if motion:
        if len(set(periods))!=1 or periods[0]<=0:raise ValueError("Check the publisher animation cadence")
        meta["source_frame_period"]=periods[0]
    if ident:
        old=template_store.get(ident)
        if old.get("asset")!=meta["asset"]:raise ValueError("Reference changed")
        for key in ("status","review","reviewed","signer"):
            if key in old:meta[key]=old[key]
    return template_store.save(meta,frames,ident or "publisher-"+path.stem,
                               expected_revision=old["revision"] if ident else None,create_only=not ident)


def install():
    storage.init()
    installed={r["asset"] for r in template_store.catalog()}
    for filename in FILES:
        if PREFIX+filename not in installed:
            yield enroll(filename)


def install_catalog(rebuild=False):
    storage.init()
    existing={r["asset"]:r for r in template_store.catalog()}
    results={}
    for label,card in template_store.ALPHABET.items():
        if card["kind"]!="static":
            results[label]=card["kind"]
            continue
        filename=card.get("reference_file") or card.get("review_file")
        if not filename:
            results[label]="pending: "+card["reference_issue"]
            continue
        old=existing.get(PREFIX+filename)
        try:
            digest=template_store.file_hash(ROOT/"assets/references/pilot"/filename)
            if digest!=(card.get("sha256") or card.get("review_sha256")):raise ValueError("Reference SHA-256 mismatch")
            if card.get("review_file") or card.get("offline_recovery"):
                from .reference_images import bundled
                row=bundled(label)
                results[label]=("failed: "+row["reason"] if row["status"]=="failed" else
                                ("installed: " if old else "generated: ")+row["status"])
            elif old and not rebuild:
                if old["digest"]!=digest or old["schema"]!=template_store.SCHEMA:
                    raise ValueError("Stored reference incompatible; inspect before --rebuild")
                results[label]="installed: "+old["status"]
            else:
                row=enroll(filename,old["id"] if old else None)
                results[label]="generated: "+row["status"]
        except (OSError,ValueError) as exc:
            results[label]="failed: "+str(exc)
    return results


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--rebuild",action="store_true")
    args=parser.parse_args()
    result=install_catalog(args.rebuild)
    from collections import Counter
    print(json.dumps(dict(total=len(result),verified_static=sum(c["kind"]=="static" for c in template_store.ALPHABET.values()),
                          counts=Counter(v.split(":")[0] for v in result.values()),letters=result),ensure_ascii=False,indent=2))
