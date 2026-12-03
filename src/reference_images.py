"""Offline photo enrollment. All validation is in the original photo's coordinate system."""
from collections import Counter
from functools import lru_cache
from threading import Lock
from pathlib import Path
from io import BytesIO
import json
import hashlib
import cv2
import mediapipe as mp
import numpy as np
from PIL import Image, ImageOps
from . import storage, template_store as store
from .templates import descriptor, CFG, SCHEMA
from .vision import ROOT

lock=Lock()
EDGES=[(0,1),(0,5),(0,9),(0,13),(0,17)]+[(i,i+1) for i in range(1,20) if i%4]
FORMATS={"JPEG":"jpg","PNG":"png","WEBP":"webp"}


@lru_cache(maxsize=4)
def detector(confidence):
    v=mp.tasks.vision
    return v.HandLandmarker.create_from_options(v.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(ROOT/"assets/hand_landmarker.task")),
        num_hands=3,min_hand_detection_confidence=confidence,min_hand_presence_confidence=confidence))


def variants(im):
    h,w=im.shape[:2];eye=np.eye(2,3)
    yield "original",im,eye
    bg=tuple(map(float,np.median(np.concatenate((im[0],im[-1],im[:,0],im[:,-1])),axis=0)))
    for ratio in (.1,.2,.3,.4):
        x,y=round(w*ratio),round(h*ratio)
        for name,color in (("matched",bg),("white",(255,)*3),("gray",(128,)*3)):
            yield f"pad-{name}-{ratio}",cv2.copyMakeBorder(im,y,y,x,x,cv2.BORDER_CONSTANT,value=color),np.array([[1.,0,x],[0,1,y]])
    for width in (320,800):
        height=round(h*width/w)
        if height<1 or height>1800:continue
        yield f"scale-{width}",cv2.resize(im,(width,height)),np.diag([width/w,height/h,1.])[:2]
    mask=np.uint8(np.linalg.norm(im.astype(float)-bg,axis=2)>48)
    cnts=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]
    if cnts:
        x,y,a,b=cv2.boundingRect(max(cnts,key=cv2.contourArea))
        dx,dy=round(.15*a),round(.15*b);left,top=max(0,x-dx),max(0,y-dy)
        if a*b>.03*w*h:yield "foreground-crop",im[top:min(h,y+b+dy),left:min(w,x+a+dx)],np.array([[1.,0,-left],[0,1,-top]])
    lab=cv2.cvtColor(im,cv2.COLOR_RGB2LAB);lab[:,:,0]=cv2.createCLAHE(2,(8,8)).apply(lab[:,:,0])
    yield "clahe",cv2.cvtColor(lab,cv2.COLOR_LAB2RGB),eye
    yield "gamma",np.uint8(255*(im/255.)**.75),eye
    yield "brightness",cv2.add(im,np.full_like(im,20)),eye
    for angle in (8,-8,90,-90,180):
        m=cv2.getRotationMatrix2D((w/2,h/2),angle,1)
        rw,rh=np.ceil(np.abs(m[:,:2])@[w,h]).astype(int)
        m[:,2]+=[(rw-w)/2,(rh-h)/2]
        yield f"rotate-{angle}",cv2.warpAffine(im,m,(rw,rh),borderValue=bg),m
    yield "reflect",cv2.flip(im,1),np.array([[-1.,0,w-1],[0,1,0]])


def restore(points,side,m,original,variant):
    h,w=original[:2];vh,vw=variant[:2]
    p=np.array(points,dtype=float)
    if p.shape!=(21,3) or not np.isfinite(p).all():raise ValueError("invalid points")
    p[:,:2]=cv2.transform((p[:,:2]*[vw,vh])[None],cv2.invertAffineTransform(m))[0]/[w,h]
    p[:,2]*=vw/(w*np.linalg.norm(m[:,0]))
    if np.linalg.det(m[:,:2])<0:side={"Right":"Left","Left":"Right"}[side]
    return dict(points=p.tolist(),side=side)


def validate(hands,count):
    if len(hands)!=count:raise ValueError("hand count")
    descriptor(hands)
    for hand in hands:
        p=np.array(hand["points"]);palm=np.linalg.norm(p[9]-p[0])
        lengths=np.array([np.linalg.norm(p[i]-p[j])/palm for i,j in EDGES])
        if lengths.min()<.025 or lengths.max()>2 or hand["side"] not in ("Left","Right"):
            raise ValueError("implausible hand geometry")


def infer(im,c):
    with lock:
        r=detector(c).detect(mp.Image(image_format=mp.ImageFormat.SRGB,data=np.ascontiguousarray(im)))
    return [([[p.x,p.y,p.z] for p in hand],side[0].category_name) for hand,side in zip(r.hand_landmarks,r.handedness)]


def recover(rgb,count,detect=infer):
    # Match the existing live detector's selfie convention before applying any retries.
    im=cv2.flip(rgb,1);good=[];errors=Counter();attempts=0;detected=0
    for confidence in CFG["reference_confidences"]:
        for name,image,m in variants(im):
            attempts+=1
            hits=detect(image,confidence)
            detected+=bool(hits)
            try:
                hands=sorted([restore(p,s,m,im.shape,image.shape) for p,s in hits],key=lambda h:h["side"])
                validate(hands,count)
            except ValueError as exc:
                errors[str(exc)]+=1
                continue
            pts=np.array([h["points"] for h in hands])
            good.append((name,confidence,hands,pts))
            peers=[]
            for method,_,hs,ps in good:
                if method==name or [h["side"] for h in hs]!=[h["side"] for h in hands]:continue
                scale=np.linalg.norm(pts[:,9]-pts[:,0],axis=1)
                distance=float(np.max(np.sqrt(np.mean(np.sum((ps-pts)**2,axis=2),axis=1))/scale))
                if distance<.12:peers.append((distance,method))
            if len(set(x[1] for x in peers))>=2:
                # Select the real observation nearest the other agreeing detections.
                cluster=[g for g in good if g[0] in {x[1] for x in peers} and [h["side"] for h in g[2]]==[h["side"] for h in hands] and np.max(np.sqrt(np.mean(np.sum((g[3]-pts)**2,axis=2),axis=1))/scale)<.12]+[good[-1]]
                best=min(cluster,key=lambda g:sum(np.linalg.norm(g[3]-v[3]) for v in cluster))
                return best[2],dict(attempts=attempts,detected=detected,valid=len(good),failed=attempts-len(good),method=best[0],confidence=best[1],agreeing_methods=len(set(g[0] for g in cluster)),max_rms_palm=max(x[0] for x in peers),errors=dict(errors))
    return [],dict(attempts=attempts,detected=detected,valid=len(good),failed=attempts-len(good),errors=dict(errors),reason="Fewer than three distinct, anatomically valid transforms agreed inside the original frame.")


def decode(data):
    with Image.open(BytesIO(data)) as pic:
        if pic.format not in FORMATS or pic.width*pic.height>12000000 or min(pic.size)<20 or max(pic.size)/min(pic.size)>10:raise ValueError("Unsupported image format or size")
        ext=FORMATS[pic.format]
        pic=ImageOps.exif_transpose(pic).convert("RGB")
        pic.thumbnail((1000,1000))
        return np.array(pic),ext


def process(path,label,asset,source,permission):
    data=path.read_bytes();digest=hashlib.sha256(data).hexdigest()
    card=store.ALPHABET[label]
    if card["kind"]!="static":raise ValueError("Static characters only")
    prior=next((r for r in store.catalog() if r.get("digest")==digest),None)
    if prior:
        if prior["label"]!=label:raise ValueError("Image already assigned to another letter")
        return dict(id=prior["id"],status=prior["status"],**prior.get("extraction",{}))
    im,_=decode(data);hands,report=recover(im,card["hands"])
    ident="photo-"+digest
    folder=storage.LOCAL/"references";folder.mkdir(exist_ok=True)
    if hands:
        view=cv2.cvtColor(im,cv2.COLOR_RGB2BGR)
        for hand in hands:
            p=np.asarray(hand["points"]);xy=np.round(np.column_stack((1-p[:,0],p[:,1]))*[view.shape[1],view.shape[0]]).astype(int)
            for i,j in EDGES:cv2.line(view,tuple(xy[i]),tuple(xy[j]),(30,220,60),2)
            for point in xy:cv2.circle(view,tuple(point),3,(0,30,255),-1)
        cv2.imwrite(str(folder/(ident+".jpg")),view)
        report["overlay"]="/media/"+ident+".jpg"
        meta=dict(label=label,hands=len(hands),kind="static",format="photograph",asset=asset,source=source,license=permission,
                  digest=digest,start=0,end=0,status="draft",signer="",extraction=report)
        fingerprint=hashlib.sha256(json.dumps(hands,sort_keys=True).encode()).hexdigest()
        if card.get("sha256")==digest and fingerprint==card.get("reviewed_landmarks_sha256"):
            meta.update(status="enabled",review="Matches visually reviewed source and landmark hashes",reviewed=storage.now())
        report["coordinate_system"]="mirrored original normalized (live convention); overlay uses unmirrored original"
        store.save(meta,[dict(t=0,hands=hands)],ident,create_only=True)
    record=dict(label=label,asset=asset,source=source,license=permission,digest=digest,schema=SCHEMA,
                id=ident if hands else None,status=meta["status"] if hands else "failed",**report)
    storage.event("photo_extraction",record)
    return record


def bundled(label):
    from .pilot import PREFIX,UPSTREAM
    from urllib.parse import quote
    card=store.ALPHABET[label];name=card.get("reference_file") or card.get("review_file")
    if not name:raise ValueError("Missing reference")
    path=ROOT/"assets/references/pilot"/name
    if store.file_hash(path)!=(card.get("sha256") or card.get("review_sha256")):raise ValueError("Reference SHA-256 mismatch")
    return process(path,label,PREFIX+name,UPSTREAM+quote(name),"GPL-3.0")


if __name__=="__main__":
    storage.init()
    for label,card in store.ALPHABET.items():
        if card["kind"]=="static":print(label,json.dumps(bundled(label),ensure_ascii=False),flush=True)
