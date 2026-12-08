"""Komutlar:  python -m ofis <komut>

  doktor               eksikleri kontrol eder
  sesleri-indir        kanalların ses modellerini indirir
  basari               en çok izlenen videoları analiz eder, kalıpları veri/basari_kaliplari/ içine yazar
  yetkilendir KANAL    bir YouTube kanalını sisteme bağlar (bir kez)
  uret [--kanal K] [--adet N]   video üretir (onaya düşürür)
  onay                 onay masasını açar (tarayıcıda)
  yukle                onaylı videoları YouTube'a yükler
  rapor                haftalık raporu yazar
  gunluk               zamanlayıcının çalıştırdığı tam gün: üret + yükle
  durum                işlerin özetini gösterir
  temizle              biten işlerin ara dosyalarını siler (3 gün), eski videoları (30 gün)
  ozet                 bugünün durum özetini yazar (veri/raporlar/)
  yayinla İŞ [İŞ...]   seçilen işleri hemen herkese açık yükler (zamanlama yok)
  panel                ofisin kontrol panelini açar (http://127.0.0.1:8770)
  cocuk-ornek KANAL    çocuk kanalı için karakter/mekan önizleme görseli çizer (veri/raporlar/)
  cocuk-hikaye KANAL DOSYA...   hazır hikaye dosyalarından (hikayeler/*.json) çocuk videosu üretir
  hatirlat             yayına giren kampanya kliplerini bildirir (30 dk Content Rewards kuralı)
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter


def dusuk_oncelik() -> None:
    """Ağır işler 'normalin altı' öncelikle çalışır; alt süreçler (ffmpeg) de bunu devralır."""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="ofis", description="Shorts Ofis", formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog=__doc__)
    alt = p.add_subparsers(dest="komut", required=True)
    alt.add_parser("doktor")
    alt.add_parser("sesleri-indir")
    y = alt.add_parser("yetkilendir")
    y.add_argument("kanal")
    u = alt.add_parser("uret")
    u.add_argument("--kanal")
    u.add_argument("--adet", type=int)
    alt.add_parser("onay")
    alt.add_parser("yukle")
    alt.add_parser("rapor")
    alt.add_parser("basari")
    alt.add_parser("gunluk")
    alt.add_parser("durum")
    alt.add_parser("hatirlat")
    alt.add_parser("temizle")
    alt.add_parser("ozet")
    alt.add_parser("havuz-kur")
    co = alt.add_parser("cocuk-ornek")
    co.add_argument("kanal")
    ch = alt.add_parser("cocuk-hikaye")
    ch.add_argument("kanal")
    ch.add_argument("dosyalar", nargs="+")
    pn = alt.add_parser("panel")
    pn.add_argument("--port", type=int)
    pn.add_argument("--acma", action="store_true", help="tarayıcıyı otomatik açma")
    yy = alt.add_parser("yayinla")
    yy.add_argument("isler", nargs="+")
    a = p.parse_args(argv)
    if a.komut in {"gunluk", "uret", "yukle", "yayinla", "cocuk-hikaye"}:
        dusuk_oncelik()
    if a.komut in KOMUT_ADLARI:
        from .olay import calisiyor

        with calisiyor("mudur", KOMUT_ADLARI[a.komut], komut=a.komut):
            return _calistir(a)
    return _calistir(a)


KOMUT_ADLARI = {
    "gunluk": "günlük çalışmayı yönetiyor (üret + yükle)",
    "uret": "video üretimini yönetiyor",
    "yukle": "onaylı videoları yüklüyor",
    "yayinla": "seçilen videoları hemen yayınlıyor",
    "rapor": "haftalık raporu hazırlıyor",
}


def _calistir(a: argparse.Namespace) -> int:
    if a.komut == "yayinla":
        # Senin komutunla: verilen işleri onaylar ve zamanlamadan HEMEN herkese açık yükler
        from .ajanlar import yukleyici
        from .cekirdek import Is, kanal
        for is_id in a.isler:
            i = Is.yukle(is_id)
            i.durum, i.veri["hemen_yayinla"] = "onaylandi", True
            i.kaydet()
            yukleyici.yukle_bir(i, kanal(i.kanal))
            i = Is.yukle(is_id)
            d = i.veri.get("youtube_durum") or {}
            print(f"{is_id}: https://youtube.com/shorts/{i.veri.get('youtube_id')}  "
                  f"gizlilik={d.get('privacyStatus', '?')}  başlık={i.veri['seo']['title']}")
            if i.veri.get("kampanya"):
                print(f"   Content Rewards'a 30 dk içinde gönder: {i.veri['kampanya']}")
        return 0
    if a.komut == "panel":
        from .panel import calistir as panel_calistir

        panel_calistir(a.port, tarayici=not a.acma)
        return 0
    if a.komut == "temizle":
        from .temizlik import temizle
        print(temizle())
        return 0
    if a.komut == "havuz-kur":  # GTA resmi görsel havuzu (Rockstar resmi medya paketi)
        from .resmi_havuz import kur

        print(f"Resmi havuz: {len(kur()['ogeler'])} dosya, kaynaklar: gorseller/gta_resmi/KAYNAKLAR.txt")
        return 0
    if a.komut == "cocuk-ornek":
        from .cocuk.onizleme import kadro_gorseli
        from .cekirdek import kanal

        print("Önizleme:", kadro_gorseli(kanal(a.kanal)))
        return 0
    if a.komut == "cocuk-hikaye":
        import json
        from pathlib import Path

        from .cekirdek import Is, kanal
        from .cocuk.hikaye import hazir_hikaye_is
        from .mudur import is_ilerlet

        k = kanal(a.kanal)
        for dosya in a.dosyalar:
            i = hazir_hikaye_is(k, json.loads(Path(dosya).read_text(encoding="utf-8")))
            is_ilerlet(i)
            i = Is.yukle(i.id)
            print(f"{i.id}: {i.durum}  {i.veri.get('baslik')}  {i.klasor / 'video.mp4'}")
            if i.veri.get("kalite_sorunlari"):
                print("   kalite:", "; ".join(i.veri["kalite_sorunlari"]))
        return 0
    if a.komut == "ozet":
        from .temizlik import gunluk_ozet
        print(gunluk_ozet())
        return 0
    if a.komut == "hatirlat":
        from .ajanlar.hatirlatici import kontrol
        print(kontrol(), "kampanya bildirimi")
        return 0

    if a.komut == "doktor":
        from .doktor import yazdir
        return 1 if yazdir() else 0
    if a.komut == "sesleri-indir":
        from .ajanlar.seslendirme import ses_indir
        from .cekirdek import kanallar
        for k in kanallar(sadece_aktif=False):
            for ses in dict.fromkeys([k["ses"], k.get("ses_yedek")] + [c.get("ses") for c in k.get("karakterler", [])]):
                if ses:
                    print("İndirildi:", ses_indir(ses))
        return 0
    if a.komut == "yetkilendir":
        from .ajanlar.yukleyici import yetkilendir
        print("Bağlanan kanal:", yetkilendir(a.kanal))
        return 0
    if a.komut == "uret":
        from .mudur import uret
        uret(a.kanal, a.adet)
        return 0
    if a.komut == "onay":
        from .ajanlar.onay import calistir
        calistir()
        return 0
    if a.komut == "yukle":
        from .ajanlar.yukleyici import yukle_hepsi
        print(yukle_hepsi(), "video yüklendi")
        return 0
    if a.komut == "basari":  # en çok izlenenleri analiz et, veri/basari_kaliplari/ dosyalarını yaz
        from . import basari
        from .cekirdek import kanallar

        basari.hepsini_guncelle()
        for k in kanallar():
            print(f"\n=== {k.get('ad') or k['id']} ===\n" + (basari.istem_notu(k["id"], ornek=8) or "Yeterli veri yok."))
        return 0
    if a.komut == "rapor":
        from .ajanlar.analist import rapor_yaz
        print(rapor_yaz())
        return 0
    if a.komut == "gunluk":
        from .mudur import gunluk_calisma
        gunluk_calisma()
        return 0
    if a.komut == "durum":
        from .cekirdek import isler
        sayim = Counter((i.kanal, i.durum) for i in isler())
        for (k, d), n in sorted(sayim.items()):
            print(f"{k:15} {d:15} {n}")
        for i in isler("hata"):
            print(f"HATA {i.id}: {i.hatalar[-1] if i.hatalar else ''}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
