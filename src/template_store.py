import hashlib
import json
from functools import lru_cache
from uuid import uuid4
import cv2
import numpy as np
from . import storage
from .templates import SCHEMA, CFG, sequence, descriptor, compare
from .vision import detect, ROOT

ALPHABET=json.loads((ROOT/"config/alphabet.json").read_text())


def extract(path,start,end):
    if not 0<=start<end or end-start>CFG["max_seconds"]: raise ValueError("0–8 секундын интервал сонгоно уу.")
    cap=cv2.VideoCapture(str(path))
    frames=[]
    try:
        if not cap.isOpened():raise ValueError("Видео уншиж чадсангүй.")
        fps=cap.get(cv2.CAP_PROP_FPS)
        if not np.isfinite(fps) or fps<1 or fps>240:raise ValueError("Видео давтамж тодорхойгүй.")
        if start:cap.set(cv2.CAP_PROP_POS_MSEC,start*1000)
        last=-1
        while len(frames)<130:
            ok,image=cap.read()
            if not ok:break
            t=cap.get(cv2.CAP_PROP_POS_MSEC)/1000
            if t<start-.05:continue
            if t>=end:break
            if last>=0 and t<=last:raise ValueError("Видеоны хугацааны тэмдэглэгээ буруу.")
            if t-last<1/16:continue
            last=t
            h,w=image.shape[:2]
            if max(w,h)>800:image=cv2.resize(image,(round(w*800/max(w,h)),round(h*800/max(w,h))))
            ok,jpeg=cv2.imencode(".jpg",image)
            if not ok:raise ValueError("Кадр уншиж чадсангүй.")
            frames.append(dict(t=t,hands=detect(jpeg.tobytes())))
    finally:cap.release()
    if not frames or end-frames[-1]["t"]>max(.18,2/fps):raise ValueError("Интервал видеоны хугацаанаас хэтэрсэн.")
    return frames


def build(meta,frames):
    if meta.get("format")=="photograph":
        if meta["kind"]!="static" or len(frames)!=1 or len(frames[0]["hands"])!=meta["hands"]:
            raise ValueError("Статик лавлах зурагт тохирох гар шаардлагатай.")
        proto={k:v[None,:] for k,v in descriptor(frames[0]["hands"]).items()}
        quality=dict(usable=1,rejected=0,motion=0.,duration=0.)
    else:
        proto,quality=sequence(frames,meta["hands"],meta["kind"],max_gap=meta.get("source_frame_period"))
    return dict(**meta,schema=SCHEMA,quality=quality,frames=frames,
                prototype={k:v.tolist() for k,v in proto.items()})


def save(meta,frames,ident=None,*,expected_revision=None,create_only=False):
    item=build(meta,frames)
    ident=ident or uuid4().hex
    meta={k:v for k,v in item.items() if k not in ("frames","prototype")}
    with storage.db() as c:
        c.execute("BEGIN IMMEDIATE")
        if meta.get("recording_id"):
            rid=meta["recording_id"]
            role=c.execute("SELECT role FROM recording_roles WHERE recording_id=?",(rid,)).fetchone()
            if role and role[0]!="enroll":raise ValueError("Бичлэгийг үнэлгээнд нөөцөлсөн.")
            duplicate=c.execute("SELECT id FROM prototypes WHERE json_extract(meta,'$.recording_id')=? AND id!=?",(rid,ident)).fetchone()
            if duplicate:raise ValueError("Prototype already exists for recording")
            proto={k:np.asarray(v) for k,v in item["prototype"].items()}
            nearest=None
            for prior in c.execute("""SELECT id,prototype FROM prototypes WHERE id!=?
                    AND json_extract(meta,'$.label')=? AND json_extract(meta,'$.hands')=?
                    AND json_extract(meta,'$.signer')=? AND json_extract(meta,'$.schema')=?
                    AND json_extract(meta,'$.kind')='static' AND json_extract(meta,'$.status')!='needs_improvement'""",
                    (ident,meta["label"],meta["hands"],meta.get("signer",""),SCHEMA)):
                score,_=compare(proto,{k:np.asarray(v) for k,v in json.loads(prior["prototype"]).items()},False)
                if nearest is None or score>nearest["score"]:nearest=dict(id=prior["id"],score=score)
            if nearest and nearest["score"]>=CFG["duplicate_pose_similarity"]:
                raise ValueError("Өмнөх байрлалтай бараг ижил · "+nearest["id"]+" · "+format(nearest["score"],".3f")+". Бичлэг хадгалагдсан.")
            meta["nearest_same_signer"]=nearest
            c.execute("INSERT OR IGNORE INTO recording_roles VALUES(?,'enroll')",(rid,))
        if expected_revision and not c.execute("SELECT 1 FROM prototypes WHERE id=? AND revision=?",(ident,expected_revision)).fetchone():
            raise ValueError("Prototype changed during rebuild")
        if create_only and c.execute("SELECT 1 FROM prototypes WHERE id=?",(ident,)).fetchone():
            raise ValueError("Prototype already installed")
        revision=uuid4().hex
        c.execute("INSERT OR REPLACE INTO prototypes VALUES(?,?,?,?,?)",
                  (ident,json.dumps(meta),json.dumps(frames),json.dumps(item["prototype"]),revision))
    return dict(id=ident,revision=revision,**meta)


def catalog():
    with storage.db() as c:
        return [dict(id=r["id"],**json.loads(r["meta"])) for r in c.execute("SELECT id,meta FROM prototypes ORDER BY rowid")]


@lru_cache(maxsize=160)
def _load(path,ident,revision):
    with storage.db() as c:
        row=c.execute("SELECT meta,prototype FROM prototypes WHERE id=? AND revision=?",(ident,revision)).fetchone()
    if row is None:return None
    meta=json.loads(row["meta"])
    if meta["schema"]!=SCHEMA or meta["status"] not in ("enabled","validated"):return None
    return dict(**meta,id=ident,revision=revision,prototype={k:np.asarray(v) for k,v in json.loads(row["prototype"]).items()})


def eligible(t):
    card=ALPHABET.get(t["label"],{})
    return (card.get("verification_status") in ("publisher-reviewed","user-confirmed") and card["kind"]==t["kind"]
            and card["hands"]==t["hands"] and (t["kind"]=="static" or CFG["recognition_mode"]=="mixed"))


def enabled():
    with storage.db() as c:keys=c.execute("SELECT id,revision FROM prototypes").fetchall()
    return [tpl for ident,rev in keys if (tpl:=_load(str(storage.LOCAL),ident,rev)) is not None and eligible(tpl)]


def get(ident):
    with storage.db() as c:row=c.execute("SELECT * FROM prototypes WHERE id=?",(ident,)).fetchone()
    if not row:raise ValueError("Загвар олдсонгүй.")
    frames=json.loads(row["frames"])
    normalized=[]
    for frame in frames:
        try:
            groups=descriptor(frame["hands"])
            normalized.append({k:v.tolist() for k,v in groups.items()})
        except ValueError:normalized.append(None)
    return dict(id=ident,frames=frames,normalized=normalized,revision=row["revision"],**json.loads(row["meta"]))


def file_hash(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()


def from_recording(rid):
    """Recover the longest uninterrupted labeled hold from the legacy static collector."""
    from datetime import datetime
    with storage.db() as c:
        rows=c.execute("SELECT * FROM frames WHERE recording_id=? ORDER BY frame_index",(rid,)).fetchall()
        existing=c.execute("SELECT id FROM prototypes WHERE json_extract(meta,'$.recording_id')=?",(rid,)).fetchone()
    if existing:return get(existing[0])
    if not rows:raise ValueError("Бичлэг олдсонгүй.")
    if ALPHABET.get(rows[0]["label"],{}).get("kind")!="static":raise ValueError("Үнэлгээний бичлэгийг загвар болгохгүй.")
    runs=[[]]
    for row in rows:
        try:
            t=datetime.fromisoformat(row["timestamp"]).timestamp()
            hands=json.loads(row["original"])
            current=descriptor(hands)
            if len(hands)!=row["hand_count"] or len(hands)!=ALPHABET[rows[0]["label"]]["hands"] or row["quality_status"]!="accepted":raise ValueError()
        except (ValueError,TypeError,KeyError):
            if runs[-1]:runs.append([])
            continue
        if runs[-1]:
            prev=runs[-1][-1]
            moved=(np.sqrt(np.mean((current["shape"]-anchor["shape"])**2))>CFG["pose_jitter"]
                   or np.linalg.norm(current["wrist"]-anchor["wrist"])/anchor["scale"].mean()>CFG["static_wrist_jitter"])
            if moved or not 0<t-prev["t"]<=CFG["max_gap"] or sorted(h["side"] for h in hands)!=sorted(h["side"] for h in prev["hands"]):
                runs.append([])
        if not runs[-1]:anchor=current
        runs[-1].append(dict(t=t,hands=hands))
    admissible=[run for run in runs if len(run)>=CFG["min_frames"] and CFG["min_seconds"]<=run[-1]["t"]-run[0]["t"]<=CFG["max_seconds"]]
    frames=max(admissible,key=len,default=[])
    if len(frames)<CFG["min_frames"]:raise ValueError("Тогтвортой кадр дутуу. Бугуй болон хуруугаа кадрт бүрэн багтааж, нэг байрлалд барина уу.")
    origin=frames[0]["t"]
    for f in frames:f["t"]-=origin
    r=rows[0]
    if any(row["label"]!=r["label"] or row["participant_id"]!=r["participant_id"] or row["session_id"]!=r["session_id"] for row in rows):
        raise ValueError("Бичлэгийн мета өгөгдөл зөрсөн.")
    meta=dict(asset=None,label=r["label"],kind="static",hands=r["hand_count"],recording_id=rid,
              source="local recording "+rid,license="local study only; redistribution unverified",
              participant_id=r["participant_id"],session_id=r["session_id"],signer=r["participant_id"],start=0,end=frames[-1]["t"],digest=hashlib.sha256(json.dumps(frames).encode()).hexdigest(),
              status="draft")
    return save(meta,frames,"recording-"+rid,create_only=True)
