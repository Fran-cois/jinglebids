"""Build the fake shop data set: labels from authorities, pages fetched with Keenable.

Labels never come from a model:
- fail (listed fake shop): one entry page per shop on the Watchlist Internet fake shop list,
  https://watchlist-internet.at/liste-betruegerischer-shops (Austrian consumer protection project).
- pass (not listed, certified): one certificate page per shop on the Austrian E-Commerce trust mark list,
  https://guetezeichen.at/zertifizierte-shops

Candidate entries were found with Keenable search on 3 Dec 2026 (see keenable_calls.jsonl).
Each home page is fetched with Keenable (batched, 20 URLs per request); if the home page links an
imprint or contact page, that page is fetched too. Sites whose home page fails or returns fewer than
MIN_CHARS characters are dropped and counted. Then 20 per class are drawn with a fixed seed and split
26 dev / 14 held-out, stratified.

Usage (keys in the environment): python -m usecases.fake-shop.collect is not importable because of the
dash, so run: python usecases/fake-shop/collect.py
"""
import csv
import hashlib
import json
import random
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO))

from review.keenable import client  # noqa: E402

DATA = HERE / "data"
SNAP = DATA / "snapshots"
SEED = 42
PER_CLASS = 20
N_DEV = 26
MIN_CHARS = 500
LIST_FAKE = "https://watchlist-internet.at/liste-betruegerischer-shops"
LIST_LEGIT = "https://guetezeichen.at/zertifizierte-shops"
W = "https://watchlist-internet.at/liste-betruegerischer-shops/shop/"
G = "https://guetezeichen.at/zertifikate/shopzertifikat/"

FAKE = """ginussland.com:ginusslandcom b-chauffage.de:b-chauffagede torrefactory.shop:torrefactoryshop
fanoshop.de:fanoshopde qpgkzptk.shop:qpgkzptkshop trinkbegleiter.shop:trinkbegleitershop deko-traum.shop:deko-traumshop
elbmarkt.com:elbmarktcom gdjgmdms.shop:gdjgmdmsshop jlifointernational.shop:jlifointernationalshop
remfpiho.shop:remfpihoshop weinvielfalt.shop:weinvielfaltshop teppichhauswohl.shop:teppichhauswohlshop
haashaas.shop:haashaasshop sonnwerkshop.de:sonnwerkshopde jfwfcrwc.shop:jfwfcrwcshop samenschmitz.shop:samenschmitzshop
bayernherrenmode.de:bayernherrenmodede gmpdgagv.shop:gmpdgagvshop sneakers-center.com:sneakers-centercom
onshoes-de.shop:onshoes-deshop schuhkomfort.shop:schuhkomfortshop
alpentrailschuhe.myshoplaza.com:alpentrailschuhemyshoplazacom fashionmode-ib.com:fashionmode-ibcom
feinehundemode.shop:feinehundemodeshop aken-mode-de.com:aken-mode-decom camper--schuhe.com:camper-schuhecom
sandalwelt.com:sandalweltcom robelshoes.at:robelshoesat styylde.shop:styyldeshop bestmodel-shop.com:bestmodel-shopcom
swatchs-outlet.de:swatchs-outletde intersport-at.shop:intersport-atshop rigando.de:rigandode
weber-werkzeug.com:weber-werkzeugcom vdel-electromenager.com:vdel-electromenagercom mobel-lenk.store:mobel-lenkstore
werkzeugerasenmaher.de:werkzeugerasenmaherde hardwarewerkzeugshop.com:hardwarewerkzeugshopcom vorwerk.deals:vorwerkdeals
mobel-wahls.shop:mobel-wahlsshop elektrohandel-schmidt.com:elektrohandel-schmidtcom hardwarewelt.com:hardwareweltcom
profiwerkbedarf.com:profiwerkbedarfcom heimwerkzeugesde.com:heimwerkzeugesdecom onlinetoolsale.com:onlinetoolsalecom
home-moebel.com:home-moebelcom megaelektronik.de:megaelektronikde werkelio.de:werkeliode akkuwerk.shop:akkuwerkshop
bauwerkhaus.com:bauwerkhauscom magnetwerk.com:magnetwerkcom gartenundwerkzeug.com:gartenundwerkzeugcom
beker-technik24.com:beker-technik24com heimkauf.myshopify.com:heimkaufmyshopifycom axdi.shop:axdishop
scheitholz.store:scheitholzstore"""

LEGIT = """lottacurls.com:lottacurlscom quelle.at:wwwquelleat al-holz.at:al-holzat mykhan.eu:mykhaneu
reifendirekt.at:httpwwwreifendirektat heysimeon.com:heysimeoncom bikepalast.com:wwwbikepalastcom
as-garten.at:wwwas-gartenat deichmann.com:deichmanncom kettner.com:wwwkettnercom eydl.shop:wwweydlshop
meinschattenplatz.at:wwwmeinschattenplatzat nfive.at:nfiveat haushaltsparadies.at:wwwhaushaltsparadiesat
decathlon.at:wwwdecathlonat whyat.com:whyatcom turek.at:turekat interspar.at:wwwintersparat
polleosport.at:polleosportat sieh-an.at:wwwsieh-anat fanshop.rosenbauer.com:fanshoprosenbauercom
oetscher.com:oetschercom pop-eyes.net:pop-eyesnet wutscher.com:wutschercom shop.jaegermeister.at:shopjaegermeisterat
brillenladen.de:wwwbrillenladende conrad.at:wwwconradat"""

SECOND_PAGE = re.compile(r"impressum|imprint|kontakt|contact|about|ueber-uns|uber-uns|über uns", re.I)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def candidates():
    out = []
    for block, label, base, lst in ((FAKE, "fail", W, LIST_FAKE), (LEGIT, "pass", G, LIST_LEGIT)):
        for pair in block.split():
            domain, slug = pair.split(":")
            out.append({"domain": domain, "label": label, "source_url": base + slug, "list_url": lst})
    return out


def site_id(domain):
    return re.sub(r"[^a-z0-9]+", "-", domain.lower()).strip("-")


def second_page(markdown, home):
    host = urllib.parse.urlparse(home).netloc.lower().removeprefix("www.")
    for m in re.finditer(r"\[([^\]\n]{0,120})\]\((https?://[^\s)]+|/[^\s)]+)\)", markdown or ""):
        text, target = m.groups()
        url = urllib.parse.urljoin(home, target.split("#", 1)[0])
        u = urllib.parse.urlparse(url)
        if u.netloc.lower().removeprefix("www.") != host:
            continue
        if SECOND_PAGE.search(text + " " + u.path):
            role = "imprint" if re.search(r"impressum|imprint", text + u.path, re.I) else "contact"
            return role, url
    return None


def write_site(sid, pages, errors):
    d = SNAP / sid / "keenable"
    (d / "texts").mkdir(parents=True, exist_ok=True)
    meta = []
    for i, p in enumerate(pages):
        name = f"texts/{i:02d}_{p['role']}.txt"
        (d / name).write_text(p["text"], encoding="utf-8")
        meta.append({"url": p["url"], "role": p["role"], "text_file": name, "fetched_at": p["fetched_at"],
                     "sha256": hashlib.sha256(p["text"].encode("utf-8")).hexdigest()})
    (d / "pages.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (d / "fetch_errors.json").write_text(json.dumps(sorted(set(errors)), indent=2) + "\n", encoding="utf-8")


def main():
    cands = candidates()
    calls = []
    homes = ["https://" + c["domain"] for c in cands]
    res = client.fetch(homes)
    calls.append({"kind": "fetch", "urls": len(homes), "requests": client.CALLS["fetch"]})
    ok, dropped = [], []
    for c, r in zip(cands, res):
        text = r.get("content") or ""
        if r.get("error") or len(text) < MIN_CHARS:
            dropped.append({**c, "reason": r.get("error") or f"only {len(text)} characters"})
        else:
            ok.append({**c, "home": {"url": "https://" + c["domain"], "role": "home", "text": text, "fetched_at": now()}})
    rng = random.Random(SEED)
    chosen = []
    for label in ("fail", "pass"):
        group = sorted((c for c in ok if c["label"] == label), key=lambda c: c["domain"])
        chosen += rng.sample(group, min(PER_CLASS, len(group)))
    # second page (imprint or contact) for the chosen sites only
    jobs = [(c, second_page(c["home"]["text"], c["home"]["url"])) for c in chosen]
    urls = [j[1][1] for j in jobs if j[1]]
    before = client.CALLS["fetch"]
    sec = dict(zip(urls, client.fetch(urls))) if urls else {}
    calls.append({"kind": "fetch", "urls": len(urls), "requests": client.CALLS["fetch"] - before})
    for c, job in jobs:
        pages, errors = [c["home"]], []
        if job:
            r = sec.get(job[1]) or {}
            if r.get("content") and not r.get("error"):
                pages.append({"url": job[1], "role": job[0], "text": r["content"], "fetched_at": now()})
            else:
                errors.append(job[1])
        c["pages"] = pages
        write_site(site_id(c["domain"]), pages, errors)
    # stratified split with a fixed seed
    rng = random.Random(SEED + 1)
    split = {}
    for label in ("fail", "pass"):
        group = [c for c in chosen if c["label"] == label]
        rng.shuffle(group)
        n_dev = round(N_DEV * len(group) / len(chosen))
        for i, c in enumerate(group):
            split[c["domain"]] = "dev" if i < n_dev else "heldout"
    with (DATA / "sites.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["site_id", "url", "label", "split", "label_source_url", "list_url", "pages"])
        for c in sorted(chosen, key=lambda c: (split[c["domain"]], c["label"], c["domain"])):
            w.writerow([site_id(c["domain"]), "https://" + c["domain"], c["label"], split[c["domain"]],
                        c["source_url"], c["list_url"], len(c["pages"])])
    labels = {"_meta": {"source": "authority lists, not a model",
                        "fail": f"listed on {LIST_FAKE} (entry page per shop in sites.csv)",
                        "pass": f"certified on {LIST_LEGIT} (certificate page per shop in sites.csv)",
                        "read_at": "2026-12-03"}}
    for c in chosen:
        labels[site_id(c["domain"])] = {"not_listed_fake": c["label"]}
    (DATA / "labels.json").write_text(json.dumps(labels, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    stats = {"candidates": len(cands), "candidates_fake": sum(c["label"] == "fail" for c in cands),
             "candidates_legit": sum(c["label"] == "pass" for c in cands),
             "fetched_ok": len(ok), "fetched_ok_fake": sum(c["label"] == "fail" for c in ok),
             "fetched_ok_legit": sum(c["label"] == "pass" for c in ok),
             "dropped": len(dropped), "dropped_fake": sum(c["label"] == "fail" for c in dropped),
             "dropped_legit": sum(c["label"] == "pass" for c in dropped),
             "dropped_list": [{"domain": d["domain"], "label": d["label"], "reason": d["reason"][:80]} for d in dropped],
             "chosen": len(chosen), "dev": sum(v == "dev" for v in split.values()),
             "heldout": sum(v == "heldout" for v in split.values()),
             "min_chars": MIN_CHARS, "seed": SEED, "keenable_fetch_requests": client.CALLS["fetch"],
             "keenable_calls": calls, "built_at": now()}
    (DATA / "collection_stats.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in stats.items() if k != "dropped_list"}, indent=1))


if __name__ == "__main__":
    main()
