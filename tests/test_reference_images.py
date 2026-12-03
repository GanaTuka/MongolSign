import numpy as np
import pytest
from src import reference_images as images


@pytest.mark.parametrize("method",["pad-gray-0.3","rotate-90","rotate--8","rotate-180","reflect"])
def test_image_coordinates(method):
    original=np.zeros((135,181,3),np.uint8)
    _,im,m=next(v for v in images.variants(original) if v[0]==method)
    p=np.random.default_rng(3).uniform(.1,.8,(21,3))
    pts=p.copy()
    pts[:,:2]=((p[:,:2]*[181,135])@m[:,:2].T+m[:,2])/[im.shape[1],im.shape[0]]
    pts[:,2]*=181*np.linalg.norm(m[:,0])/im.shape[1]
    restored=images.restore(pts,"Left" if method=="reflect" else "Right",m,original.shape,im.shape)
    assert restored["side"]=="Right" and np.allclose(restored["points"],p)


def test_recovery_restores_and_rejects_invalid():
    from test_templates import clip
    hands=clip()[0]["hands"]
    original=np.zeros((100,100,3),np.uint8)
    def detect(im,c):
        if im.shape==original.shape:return []
        ratio=im.shape[0]/100
        p=np.array(hands[0]["points"]);p[:,:2]=(p[:,:2]+(ratio-1)/2)/ratio;p[:,2]/=ratio
        return [(p,hands[0]["side"])]
    out,r=images.recover(original,1,detect)
    assert r["failed"]==1 and r["valid"]==3 and np.allclose(out[0]["points"],hands[0]["points"])
    with pytest.raises(ValueError):images.validate([dict(side="Left",points=[[.5,.5,0]]*21)],1)


def test_classification():
    from src.template_store import ALPHABET,eligible
    assert ALPHABET["Ч"]["review_history"][0]["kind"]=="unverified"
    assert eligible(dict(label="Ч",kind="static",hands=1))
    assert all(not eligible(dict(label=l,kind="dynamic",hands=1)) for l in "ДЁЗЙКӨЦЩЪЬ")


def test_bulk_file_endpoint_is_idempotent(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    import app
    from src import storage,template_store
    from src.vision import ROOT
    monkeypatch.setattr(storage,"LOCAL",tmp_path)
    storage.init()
    client=TestClient(app.app)
    data=(ROOT/"assets/references/pilot/Ч.JPG").read_bytes()
    args=dict(filename="Ч_01.jpeg",source="GPL publisher",permission="GPL-3.0",authorized=True)
    for _ in range(2):
        response=client.post("/api/templates/photos/import",params=args,content=data)
        assert response.is_success and response.json()["status"]=="draft"
    assert len(template_store.catalog())==1
    assert client.get("/api/templates/photos/history").json()[0]["overlay"]
    args["filename"]="З.png"
    assert client.post("/api/templates/photos/import",params=args,content=data).status_code==422
