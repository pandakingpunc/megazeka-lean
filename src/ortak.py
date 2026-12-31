"""Megazeka-Lean ortak tanımları: sabit sistem istemleri ve ChatML mesaj kurma.

Eğitim, doğrulama, Colab tahmini ve ilerideki masaüstü uygulaması aynı modülü kullanır.
"""

LEAN_TOOLCHAIN = "leanprover/lean4:v4.37.1"
MATHLIB_REV = "v4.37.1"

SISTEM_IFADE = (
    "Sen Megazeka-Lean'sin. Kullanıcının Türkçe matematik ifadesini, eşitsizliğini veya "
    "teoremini geçerli Lean 4 (Mathlib4) koduna dönüştür. Yalnız saf Lean 4 bildirimini "
    "(theorem/lemma/def) yaz; import Mathlib, markdown kod bloğu, sohbet veya açıklama ekleme. "
    "İspat gövdesini := by sorry ile bitir."
)

SISTEM_ISPAT = (
    "Sen Megazeka-Lean'sin. Kullanıcının Türkçe matematik önermesini geçerli Lean 4 "
    "(Mathlib4) teoremine çevir ve sorry kullanmadan eksiksiz ispatla. Yalnız saf Lean 4 "
    "kodunu yaz; import Mathlib, markdown kod bloğu, sohbet veya açıklama ekleme."
)

MOD_SISTEM = {
    "ifade": SISTEM_IFADE,
    "ispat": SISTEM_ISPAT,
}

GECERLI_KATEGORILER = {
    "cebir",
    "esitsizlik",
    "sayi_teorisi",
    "mantik",
    "kume_fonksiyon",
    "dizi_toplam",
    "analiz",
    "lineer_karmasik",
    "soyut_cebir",
    "kombinatorik_liste",
    "onarim",
}

GECERLI_STILLER = {
    "sozel",
    "klavye",
    "gurultulu",
    "karma",
    "onarim",
}


def sistem_metni(mod: str, yonerge: bool = True) -> str | None:
    """yonerge=False ise None (çıplak girdi) döner."""
    if not yonerge:
        return None
    if mod not in MOD_SISTEM:
        raise ValueError(f"Bilinmeyen mod: {mod!r} (beklenen: 'ifade' veya 'ispat')")
    return MOD_SISTEM[mod]


def mesajlar(girdi: str, mod: str = "ifade", yonerge: bool = True, cevap: str | None = None) -> list[dict]:
    """ChatML uyumlu messages listesi kurar."""
    m: list[dict] = []
    s = sistem_metni(mod, yonerge=yonerge)
    if s:
        m.append({"role": "system", "content": s})
    m.append({"role": "user", "content": girdi})
    if cevap is not None:
        m.append({"role": "assistant", "content": cevap})
    return m
