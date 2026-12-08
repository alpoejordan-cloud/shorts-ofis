"""Başarı kalıpları: kanalın EN ÇOK izlenen videolarını analiz eder, kalıcı veri deposuna yazar
(veri/basari_kaliplari/<kanal>.json) ve konu seçimi, kanca/başlık ve senaryo yazımı bu dosyadan beslenir.

Mantık:
- Yalnız yayında en az 48 saat geçmiş videolar karşılaştırılır (yeni videonun izlenmesi henüz oturmamıştır).
- "Kazanan" = kanal medyanının en az 2 katı izlenen ya da ilk %20'deki video; "kaybeden" = en alttaki %30.
- Kazanan/kaybeden örnekleri yapay zekaya verilir; o da tekrar kullanılabilir dersler çıkarır
  (konu türü, kanca kalıbı, başlık kalıbı, kaçınılacaklar). Yapay zeka yoksa yalnız örnekler kullanılır.
- Ana kayıt (gecmis) eski videolar silinse bile kalır: her ölçülen video bir satır olarak birikir.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from .cekirdek import VERI, Is, gunluk_al, isler, kanallar

log = gunluk_al("basari")
KLASOR = VERI / "basari_kaliplari"
EN_AZ_SAAT = 48


def _yol(kanal_id: str):
    return KLASOR / f"{kanal_id}.json"


def oku(kanal_id: str) -> dict[str, Any]:
    yol = _yol(kanal_id)
    if not yol.exists():
        return {}
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _yas_saat(i: Is, simdi: datetime) -> float | None:
    zaman = i.veri.get("yayin_zamani") or i.olusturma
    try:
        t = datetime.fromisoformat(str(zaman))
    except ValueError:
        return None
    if t.tzinfo is not None:
        t = t.astimezone().replace(tzinfo=None)
    return (simdi - t).total_seconds() / 3600


def satir(i: Is, yas: float | None = None) -> dict[str, Any]:
    v = i.veri
    senaryo = str(v.get("senaryo", ""))
    zaman = str(v.get("yayin_zamani") or i.olusturma)
    return {
        "is_id": i.id,
        "youtube_id": v.get("youtube_id"),
        "izlenme": int(v.get("istatistik", {}).get("izlenme", 0)),
        "begeni": int(v.get("istatistik", {}).get("begeni", 0)),
        "yas_saat": round(yas) if yas is not None else None,
        "yayin": zaman[:16],
        "baslik": v.get("baslik"),
        "kanca": v.get("kanca_metni"),
        "ilk_cumle": senaryo.split(".")[0][:160] if senaryo else "",
        "konu": v.get("konu"),
        "format": v.get("format"),
        "mod": v.get("mod", "normal"),
        "gorsel_modu": v.get("gorsel_modu", "fotograf"),
        "sure": v.get("sure"),
        "kelime": len(senaryo.split()),
        "yazar": v.get("yazar"),
    }


def ayir(satirlar: list[dict[str, Any]]) -> tuple[list[dict], list[dict], float]:
    """(kazananlar, kaybedenler, medyan). En az 6 ölçüm yoksa ayırmaz."""
    if len(satirlar) < 6:
        return [], [], 0.0
    sirali = sorted(satirlar, key=lambda s: s["izlenme"], reverse=True)
    med = float(median(s["izlenme"] for s in sirali))
    ust = max(1, round(len(sirali) * 0.2))
    kazanan = [s for n, s in enumerate(sirali) if n < ust or s["izlenme"] >= max(2 * med, med + 20)]
    alt = max(1, round(len(sirali) * 0.3))
    kaybeden = [s for s in sirali[-alt:] if s not in kazanan]
    return kazanan[:15], kaybeden[:15], med


def _dersler(k: dict[str, Any], kazanan: list[dict], kaybeden: list[dict], med: float) -> dict[str, Any] | None:
    from . import gemini
    from .yapay_zeka import sor_json

    sade = lambda L: [{x: s.get(x) for x in ("izlenme", "baslik", "kanca", "ilk_cumle", "konu", "format", "sure")}  # noqa: E731
                      for s in L]
    sistem = ("You are a YouTube Shorts data analyst. Compare this channel's top-performing Shorts with its worst ones "
              "and extract reusable, concrete patterns: which TOPIC TYPES win, which HOOK patterns (first words) win, "
              "which TITLE patterns win, and what to AVOID. Be specific to this data (quote the examples), no generic "
              "advice. Respond with JSON only.")
    kullanici = json.dumps({"channel": k.get("ad") or k["id"], "niche": k.get("nis"), "median_views": med,
                            "top": sade(kazanan), "worst": sade(kaybeden)}, ensure_ascii=False) + (
        '\n\nJSON: {"konu_kaliplari": ["..."], "kanca_kaliplari": ["..."], "baslik_kaliplari": ["..."], '
        '"kacin": ["..."], "ozet": "one sentence: what kind of video this channel should make more of"}  '
        "(write in English, 2-5 short items per list)")
    cevap = gemini.sor_json(sistem, kullanici, sicaklik=0.2) if gemini.hazir_mi() else None
    if not isinstance(cevap, dict):
        try:
            cevap = sor_json(sistem, kullanici, sicaklik=0.2)
        except Exception as e:
            log.warning("%s: dersler çıkarılamadı: %s", k["id"], e)
            return None
    if not isinstance(cevap, dict):
        return None
    temiz = {a: [str(x) for x in cevap.get(a, []) if str(x).strip()][:5]
             for a in ("konu_kaliplari", "kanca_kaliplari", "baslik_kaliplari", "kacin")}
    temiz["ozet"] = str(cevap.get("ozet", ""))[:300]
    return temiz


def guncelle(k: dict[str, Any], simdi: datetime | None = None, llm: bool = True) -> dict[str, Any]:
    simdi = simdi or datetime.now()
    eski = oku(k["id"])
    gecmis: dict[str, dict] = {s["is_id"]: s for s in eski.get("gecmis", []) if s.get("is_id")}
    for i in isler("yuklendi", k["id"]):
        if "istatistik" not in i.veri or not i.veri.get("youtube_id"):
            continue
        if i.veri["istatistik"].get("gizlilik") not in (None, "public"):
            continue
        yas = _yas_saat(i, simdi)
        if yas is None or yas < EN_AZ_SAAT:
            continue
        gecmis[i.id] = satir(i, yas)
    satirlar = list(gecmis.values())
    kazanan, kaybeden, med = ayir(satirlar)
    veri: dict[str, Any] = {
        "kanal": k["id"], "guncelleme": simdi.isoformat(timespec="minutes"),
        "olculen": len(satirlar), "medyan": med,
        "kazananlar": kazanan, "kaybedenler": kaybeden,
        "dersler": eski.get("dersler"),
        "gecmis": sorted(satirlar, key=lambda s: s.get("yayin") or "")[-400:],
    }
    imza = sorted(s["is_id"] for s in kazanan)
    if llm and kazanan and (imza != eski.get("_imza") or not eski.get("dersler")):
        veri["dersler"] = _dersler(k, kazanan, kaybeden, med) or eski.get("dersler")
    veri["_imza"] = imza
    KLASOR.mkdir(parents=True, exist_ok=True)
    _yol(k["id"]).write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("%s: başarı kalıpları güncellendi (%d ölçüm, %d kazanan, medyan %.0f)",
             k["id"], len(satirlar), len(kazanan), med)
    return veri


def hepsini_guncelle(istatistik: bool = True) -> None:
    if istatistik:
        try:
            from .ajanlar.analist import istatistik_topla

            istatistik_topla()
        except Exception as e:
            log.warning("İstatistik toplanamadı: %s", e)
    for k in kanallar():
        try:
            guncelle(k)
        except Exception as e:
            log.warning("%s: başarı kalıpları güncellenemedi: %s", k["id"], e)


def bugun_guncellendi_mi(kanal_id: str, simdi: datetime | None = None) -> bool:
    t = oku(kanal_id).get("guncelleme")
    try:
        return bool(t) and (simdi or datetime.now()) - datetime.fromisoformat(t) < timedelta(hours=12)
    except ValueError:
        return False


def istem_notu(kanal_id: str, ornek: int = 5) -> str:
    """Yapay zeka istemlerine eklenen kısa not: kazanan örnekler + dersler. Veri yoksa boş."""
    v = oku(kanal_id)
    if not v.get("kazananlar"):
        return ""
    satir_ = []
    satir_.append(f"THIS CHANNEL'S REAL DATA (median {v.get('medyan', 0):.0f} views per Short). "
                  "Make the new video like the WINNERS, not like the LOSERS.")
    satir_.append("WINNERS:")
    satir_ += [f'- {s["izlenme"]} views | title: {s.get("baslik")} | hook: {s.get("kanca")} | topic: {s.get("konu")}'
               for s in v["kazananlar"][:ornek]]
    if v.get("kaybedenler"):
        satir_.append("LOSERS:")
        satir_ += [f'- {s["izlenme"]} views | title: {s.get("baslik")} | topic: {s.get("konu")}'
                   for s in v["kaybedenler"][:3]]
    d = v.get("dersler") or {}
    for ad, baslik in (("konu_kaliplari", "Winning topic types"), ("kanca_kaliplari", "Winning hook patterns"),
                       ("baslik_kaliplari", "Winning title patterns"), ("kacin", "Avoid")):
        if d.get(ad):
            satir_.append(f"{baslik}: " + " | ".join(d[ad]))
    if d.get("ozet"):
        satir_.append("Summary: " + d["ozet"])
    return "\n".join(satir_)
