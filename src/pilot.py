"""Reproduce the five reviewed publisher references without network access."""
from io import BytesIO
from pathlib import Path
from urllib.parse import quote
from PIL import Image, ImageSequence
from . import storage, template_store
from .vision import ROOT, detect

FILES=("А.JPG","М.JPG","Т.JPG","Ш.JPG","З.gif")
PREFIX="/references/pilot/"
UPSTREAM="https://github.com/tortuvshin/sign-android/blob/9da2e73c1041465551a06813f6ee9435b1ceea38/app/src/main/assets/catAlphabet/"


def enroll(filename,ident=None):
    if filename not in FILES:raise ValueError("Лавлах файл олдсонгүй.")
    path=ROOT/"assets/references/pilot"/filename
    motion=filename.endswith(".gif")
    frames=[];periods=[];elapsed=0.
    with Image.open(path) as im:
        for f in ImageSequence.Iterator(im):
            buf=BytesIO()
            f.convert("RGB").save(buf,format="JPEG",quality=95)
            frames.append(dict(t=elapsed,hands=detect(buf.getvalue() if motion else path.read_bytes())))
            period=f.info.get("duration",0)/1000
            periods.append(period);elapsed+=period
    meta=dict(label=path.stem,kind="dynamic" if motion else "static",hands=1,
              asset=PREFIX+filename,format="timed-animation" if motion else "photograph",
              source=UPSTREAM+quote(filename),license="GPL-3.0, see /references/pilot/LICENSE",
              digest=template_store.file_hash(path),status="enabled",start=0,end=elapsed,
              review="Publisher-labeled educational reference; hand count and pose/sequence visually checked.",
              reviewed=storage.now(),signer="")
    if motion:
        if len(set(periods))!=1 or periods[0]<=0:raise ValueError("Check the publisher animation cadence")
        meta["source_frame_period"]=periods[0]
    return template_store.save(meta,frames,ident)


def install():
    storage.init()
    installed={r["asset"] for r in template_store.catalog()}
    for filename in FILES:
        if PREFIX+filename not in installed:
            yield enroll(filename)


if __name__=="__main__":
    for item in install():print(item["label"],item["kind"],item["quality"]["usable"])
