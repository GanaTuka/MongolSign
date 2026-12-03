"""Refresh public metadata only; never fetch video bodies."""
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]


def discover():
    home=BeautifulSoup(urlopen("https://mnsl.mn/",timeout=15).read(),"html.parser")
    page=next(a["href"] for a in home.select("a[href]") if a.get_text(strip=True)=="Хурууны үсэг")
    if urlsplit(page).hostname!="mnsl.mn": raise ValueError("Unexpected source host")
    soup=BeautifulSoup(urlopen(page,timeout=15).read(),"html.parser")
    clips={}
    for video in soup.select("main video[src]"):
        url=video["src"]
        m=re.fullmatch(r"\d+\.-([А-ЯЁӨҮ])\.mp4",unquote(urlsplit(url).path).split("/")[-1])
        if m and urlsplit(url).hostname=="mnsl.mn":
            label=m[1]
            if label in clips: raise ValueError("Ambiguous duplicate label: "+label)
            clips[label]=url
    if set(clips)!=set(json.loads((ROOT/"config/alphabet.json").read_text())):
        raise ValueError("Source labels changed; inspect before replacing catalog")
    return dict(page=page,license="reuse-unconfirmed",verification="publisher-filename",
                secondary="https://www.youtube.com/watch?v=eu60B3VrGuk",clips=clips)


if __name__=="__main__":
    catalog=discover()
    (ROOT/"config/reference_sources.json").write_text(json.dumps(catalog,indent=2,ensure_ascii=False)+"\n")
