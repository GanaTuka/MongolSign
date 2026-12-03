import json
from PIL import Image
from pathlib import Path
from typing import Literal
from uuid import uuid4
from fastapi import APIRouter, Request, HTTPException, Query
from pydantic import BaseModel, Field
from . import storage, template_store as store
from .templates import CFG
from .recognition import Recognizer, replay
from threading import Lock
from time import monotonic
from .vision import ROOT

router=APIRouter(prefix="/api/templates")
sources=json.loads((ROOT/"config/reference_sources.json").read_text())


class PointHand(BaseModel):
    side:Literal["Left","Right"]
    points:list[tuple[float,float,float]]=Field(min_length=21,max_length=21)


class Observation(BaseModel):
    t:float=Field(allow_inf_nan=False)
    hands:list[PointHand]=Field(max_length=3)


class Match(BaseModel):
    frames:list[Observation]=Field(min_length=1,max_length=160)


class Spec(BaseModel):
    asset:str=Field(pattern=r"^/media/[a-f0-9]{32}\.(mp4|webm)$")
    label:str=Field(min_length=1,max_length=1)
    kind:Literal["static","dynamic"]
    hands:Literal[1,2]
    source:str=Field(min_length=1,max_length=500)
    license:str=Field(min_length=1,max_length=500)
    start:float=Field(ge=0,allow_inf_nan=False)
    end:float=Field(gt=0,allow_inf_nan=False)
    signer:str=Field(default="",max_length=64)


# Browser tabs use independent IDs. A generation change invalidates held poses after review.
_streams={}
_stream_lock=Lock()


def live(stream_id,t,hands,templates,**options):
    key=(tuple((r["id"],r["revision"]) for r in templates),json.dumps(options,sort_keys=True))
    with _stream_lock:
        now=monotonic()
        for expired in [k for k,v in _streams.items() if now-v[0]>60]:
            del _streams[expired]
        entry=_streams.get(stream_id)
        if entry is None or entry[1]!=key:
            if len(_streams)>=32:del _streams[min(_streams,key=lambda k:_streams[k][0])]
            engine=Recognizer(**options)
        else:engine=entry[2]
        _streams[stream_id]=(now,key,engine)
        return engine.update(t,hands,templates)


@router.get("")
def catalog():
    reports=storage.events("template_evaluation")
    active=store.enabled()
    current=sorted((t["id"],t["digest"]) for t in active)
    latest=next((r for r in reversed(reports) if sorted((t["id"],t["digest"]) for t in r["templates"])==current),None)
    evaluation=latest["metrics"]["temporal"]["per_character"] if latest else {}
    return dict(items=store.catalog(),evaluation=evaluation,active=[t["id"] for t in active],sources=sources,settings=CFG)


@router.post("/match")
def match(body:Match,profile:Literal["general","personal","hybrid"]="general",participant:str=""):
    frames=[x.model_dump() for x in body.frames]
    from .calibration import library,rules
    return replay(frames,library(store.enabled(),profile,participant),method="hybrid" if profile=="hybrid" else "nearest",
                  enhanced=profile!="general",settings=rules(participant) if profile=="hybrid" else {})


@router.post("/media")
async def upload(request:Request):
    folder=storage.LOCAL/"references"
    folder.mkdir(exist_ok=True)
    target=folder/(uuid4().hex+".part")
    try:
        size=0
        with target.open("xb") as f:
            async for chunk in request.stream():
                size+=len(chunk)
                if size>150_000_000:raise HTTPException(413,"150 МБ хүртэл видео сонгоно уу.")
                f.write(chunk)
        with target.open("rb") as f:head=f.read(12)
        ext="mp4" if head[4:8]==b"ftyp" else "webm" if head.startswith(bytes.fromhex("1a45dfa3")) else ""
        if not ext:raise ValueError("MP4 эсвэл WebM видео шаардлагатай.")
        file=target.with_suffix("."+ext)
        target.replace(file)
        return {"asset":"/media/"+file.name}
    finally:target.unlink(missing_ok=True)


def generate(s,ident=None):
    if s.label not in storage.cards():raise ValueError("Үсэг буруу.")
    path=storage.LOCAL/"references"/Path(s.asset).name
    if not path.is_file():raise ValueError("Лавлах видео олдсонгүй.")
    frames=store.extract(path,s.start,s.end)
    return store.save(dict(**s.model_dump(),digest=store.file_hash(path),status="draft"),frames,ident)


@router.post("")
def create(s:Spec):
    return generate(s)


@router.get("/{ident}")
def inspect(ident:str):
    return store.get(ident)


@router.put("/{ident}")
def regenerate(ident:str,s:Spec):
    store.get(ident)
    return generate(s,ident)


@router.post("/{ident}/review")
def review(ident:str,status:Literal["enabled","needs_improvement","validated"],note:str="",revision:str=""):
    if not note.strip() or len(note)>500:raise ValueError("Шалгалтын тэмдэглэл оруулна уу.")
    with storage.db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT meta,revision FROM prototypes WHERE id=?",(ident,)).fetchone()
        if not row:raise ValueError("Загвар олдсонгүй.")
        if revision and row["revision"]!=revision:raise HTTPException(409,"Загвар өөрчлөгдсөн. Дахин шалгана уу.")
        meta=json.loads(row[0]);meta.update(status=status,review=note,reviewed=storage.now())
        c.execute("UPDATE prototypes SET meta=?,revision=? WHERE id=?",(json.dumps(meta),uuid4().hex,ident))
    return dict(id=ident,**meta)


@router.delete("/{ident}")
def delete(ident:str):
    with storage.db() as c:c.execute("DELETE FROM prototypes WHERE id=?",(ident,))
    return {"deleted":ident}


@router.post("/recording/{rid}")
def import_recording(rid:str):
    return store.from_recording(rid)


@router.post("/{ident}/rebuild")
def rebuild_pilot(ident:str):
    from . import pilot
    item=store.get(ident)
    if not (item.get("asset") or "").startswith(pilot.PREFIX):
        raise ValueError("Эх лавлах файл шаардлагатай.")
    return pilot.enroll(Path(item["asset"]).name,ident)


@router.post("/photos/import")
async def import_photo(request:Request,filename:str,source:str=Query(min_length=1,max_length=500),
                       permission:str=Query(min_length=1,max_length=500),authorized:bool=False):
    from . import reference_images as images
    import re
    import hashlib
    from starlette.concurrency import run_in_threadpool
    if not authorized or not permission.strip() or not source.strip():raise ValueError("Зургийн эх сурвалж, ашиглах эрх шаардлагатай.")
    tokens=re.findall(r"[А-ЯЁӨҮ]+",Path(filename).stem.upper())
    labels=[s for s in tokens if s in store.ALPHABET]
    if len(labels)!=1 or store.ALPHABET[labels[0]]["kind"]!="static":raise ValueError("Файлын нэрэнд нэг статик үсэг оруулна уу.")
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>12_000_000:raise ValueError("Зураг хэт том.")
        data.extend(chunk)
    try:_,ext=images.decode(data)
    except (OSError,Image.DecompressionBombError) as exc:raise ValueError("Зураг уншиж чадсангүй.") from exc
    folder=storage.LOCAL/"references";folder.mkdir(exist_ok=True)
    path=folder/(hashlib.sha256(data).hexdigest()+"."+ext)
    if not path.exists():
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=folder,delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(path)
    return await run_in_threadpool(images.process,path,labels[0],"/media/"+path.name,source,permission)


@router.get("/photos/history")
def photo_history():
    return list({r["digest"]:r for r in storage.events("photo_extraction")}.values())


@router.post("/photos/retry")
def retry_photo(label:str="",digest:str=""):
    from . import reference_images as images
    if digest:
        record=next((r for r in photo_history() if r["digest"]==digest),None)
        if not record:raise ValueError("Зураг олдсонгүй.")
        if record["asset"].startswith("/media/"):
            path=storage.LOCAL/"references"/Path(record["asset"]).name
            if store.file_hash(path)!=digest:raise ValueError("Image digest mismatch")
            return images.process(path,record["label"],record["asset"],record["source"],record["license"])
        label=record["label"]
    if label not in store.ALPHABET or store.ALPHABET[label]["kind"]!="static":raise ValueError("Статик үсэг сонгоно уу.")
    return images.bundled(label)
