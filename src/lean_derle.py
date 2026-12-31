"""Megazeka-Lean gerçek Lean 4 + Mathlib4 toplu derleyici ve BEq+ anlamsal denklik motoru.

Özellikler:
  1. yapi_denetle(cikti, mod): Hızlı statik ve disiplin kuralları (import yok, fence yok,
     sohbet yok; ifade modunda := by sorry zorunlu, ispat modunda sorry/admit/axiom yasak).
  2. lean_toplu_derle(kayitlar): Dosya başına tek `import Mathlib` ile paralel parçalarda
     gerçek Lean 4 (v4.37.1) + Mathlib4 derlemesi. Parçada hata çıkarsa komşu örneklerin
     etkilenmemesi için bozuk adaylar otomatik izole edilip tekil/ikili tekrar kontrol edilir.
  3. beq_toplu_kontrol(ciftler): Derlenen (pred, gold) çiftleri için hafif deterministik
     taktiklerle çift yönlü anlamsal denklik (`P_pred ↔ P_gold`) kontrolü.

Kullanım:
  .venv\\Scripts\\python.exe src/lean_derle.py data/raw/dogal_p01.jsonl --workers 4
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
LEAN_PROJE = KOK / "tools" / "lean_verify"

YASAK_ONEK_RE = re.compile(
    r"^(işte\b|here\s+is\b|lean\s*4?\s*(kodu)?\s*:|çıktı\s*:|cevap\s*:|ispat\s*:|```)",
    re.I,
)
BILDIRIM_RE = re.compile(r"^\s*(?:@\[.*?\]\s*)*(?:noncomputable\s+|private\s+|protected\s+)?(theorem|lemma|def|abbrev|structure|inductive|example)\b", re.M)
YASAK_ISPAT_RE = re.compile(r"\b(sorry|admit|axiom|native_decide)\b")
YASAK_HER_MOD_RE = re.compile(r"\b(admit|axiom|native_decide)\b|\b(exact\?|apply\?|simp\?)|^\s*#(eval|print|check|reduce)\b", re.M)
IMPORT_RE = re.compile(r"^\s*import\s+", re.M)
SORRY_RE = re.compile(r"\bsorry\b")
LEAN_DIAG_RE = re.compile(r"^.*?:(\d+):(\d+):\s*(error|warning|info)(?:\([^)]*\))?:\s*(.*)$")


def yorumlari_temizle(kod: str) -> str:
    """Satır ve blok Lean yorumlarını (kaba ama güvenli) soyar."""
    s = re.sub(r"/-.*?-/", " ", kod, flags=re.S)
    s = re.sub(r"--[^\n]*", "", s)
    return s


def yapi_denetle(cikti: str, mod: str) -> list[str]:
    """Hızlı statik ve saf çıktı disiplin kontrolü."""
    hatalar: list[str] = []
    t = (cikti or "").strip()
    if not t:
        return ["bos_cikti"]
    if "```" in t:
        hatalar.append("markdown_fence")
    if YASAK_ONEK_RE.match(t):
        hatalar.append("sohbet_oneki")
    if IMPORT_RE.search(t):
        hatalar.append("import_yasak")

    temiz = yorumlari_temizle(t)
    if not BILDIRIM_RE.search(temiz):
        hatalar.append("bildirim_yok")

    m_yasak = YASAK_HER_MOD_RE.search(temiz)
    if m_yasak:
        hatalar.append(f"yasak_anahtar:{m_yasak.group(0).strip()}")

    if mod == "ifade":
        if not SORRY_RE.search(temiz):
            hatalar.append("ifade_modunda_sorry_eksik")
    elif mod == "ispat":
        m_ispat = YASAK_ISPAT_RE.search(temiz)
        if m_ispat:
            hatalar.append(f"ispat_modunda_yasak:{m_ispat.group(1)}")
    else:
        hatalar.append(f"bilinmeyen_mod:{mod}")

    return hatalar


def lake_ortami() -> tuple[str, dict[str, str]]:
    """lake yürütülebilirini ve PATH ortamını döner."""
    env = os.environ.copy()
    elan_bin = Path.home() / ".elan" / "bin"
    if elan_bin.is_dir():
        env["PATH"] = str(elan_bin) + os.pathsep + env.get("PATH", "")
    lake = shutil.which("lake", path=env.get("PATH"))
    if not lake:
        raise FileNotFoundError(
            "lake bulunamadi. elan / Lean 4 kurulu olmali (~/.elan/bin/lake)."
        )
    return lake, env


def lean_hazir_mi() -> bool:
    try:
        lake_ortami()
    except FileNotFoundError:
        return False
    return (LEAN_PROJE / "lakefile.toml").is_file() and (LEAN_PROJE / ".lake").is_dir()


def _calistir_lean_dosyasi(dosya: Path, timeout: int = 180) -> tuple[int, str, str]:
    lake, env = lake_ortami()
    proc = subprocess.run(
        [lake, "env", "lean", str(dosya)],
        cwd=str(LEAN_PROJE),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _parca_derle(
    parca: list[tuple[int, str, str, str]],
    tmp_dir: Path,
    parca_id: str,
    timeout: int = 180,
) -> dict[int, tuple[bool, list[str]]]:
    """Bir parça kaydı tek .lean dosyasında derler; hata olursa komşuları korumak için izole eder.

    parca elemanı: (orijinal_indeks, id, mod, cikti)
    """
    if not parca:
        return {}

    satirlar = ["import Mathlib", ""]
    araliklar: list[tuple[int, int, int, str, str, str]] = []
    cur_line = 3  # 1-tabanlı

    for k, (idx, rid, mod, kod) in enumerate(parca):
        ns = f"_MzEx_{parca_id}_{k}"
        govde_satirlari = kod.strip().splitlines()
        bas = cur_line
        satirlar.append(f"namespace {ns}")
        satirlar.extend(govde_satirlari)
        satirlar.append(f"end {ns}")
        satirlar.append("")
        son = bas + len(govde_satirlari) + 1  # end satırı dahil
        araliklar.append((bas, son, idx, rid, mod, kod))
        cur_line = son + 2

    lean_dosya = tmp_dir / f"chunk_{parca_id}.lean"
    lean_dosya.write_text("\n".join(satirlar) + "\n", encoding="utf-8", newline="\n")

    try:
        rc, out, err = _calistir_lean_dosyasi(lean_dosya, timeout=timeout)
    except subprocess.TimeoutExpired:
        if len(parca) == 1:
            idx, rid, mod, _ = parca[0]
            return {idx: (False, [f"lean_timeout_{timeout}s"])}
        orta = len(parca) // 2
        sol = _parca_derle(parca[:orta], tmp_dir, f"{parca_id}_a", timeout=timeout)
        sag = _parca_derle(parca[orta:], tmp_dir, f"{parca_id}_b", timeout=timeout)
        return {**sol, **sag}
    finally:
        try:
            lean_dosya.unlink(missing_ok=True)
        except OSError:
            pass

    birlesik = "\n".join(x for x in (out, err) if x)
    item_hatalari: dict[int, list[str]] = {idx: [] for idx, _, _, _ in parca}
    item_sorry: dict[int, bool] = {idx: False for idx, _, _, _ in parca}
    eslesmeyen_hata = False

    def satir_bul(lineno: int) -> int | None:
        for bas, son, idx, _, _, _ in araliklar:
            if bas <= lineno <= son:
                return idx
        return None

    for line in birlesik.splitlines():
        m = LEAN_DIAG_RE.match(line)
        if not m:
            continue
        lineno = int(m.group(1))
        sev = m.group(3)
        msg = m.group(4).strip()
        hedef = satir_bul(lineno)
        if sev == "error":
            if hedef is not None:
                item_hatalari[hedef].append(f"L{lineno}: {msg}")
            else:
                eslesmeyen_hata = True
        elif sev == "warning" and "declaration uses 'sorry'" in msg:
            if hedef is not None:
                item_sorry[hedef] = True

    # Sözdizimi bozukluğu (kapanmamış parantez/end vb.) komşuları bozabilir;
    # normal tip/taktik hataları namespace sınırında izole kalır.
    SYNTAX_CASCADE_RE = re.compile(r"unexpected end of input|expected 'end'|invalid end|unterminated", re.I)
    hatali_idxs = [idx for idx, v in item_hatalari.items() if v]
    kaskad_suphesi = (
        eslesmeyen_hata
        or (rc != 0 and not hatali_idxs)
        or any(SYNTAX_CASCADE_RE.search(e) for idx in hatali_idxs for e in item_hatalari[idx])
    )
    if kaskad_suphesi and len(parca) > 1:
        orta = len(parca) // 2
        sol = _parca_derle(parca[:orta], tmp_dir, f"{parca_id}_a", timeout=timeout)
        sag = _parca_derle(parca[orta:], tmp_dir, f"{parca_id}_b", timeout=timeout)
        return {**sol, **sag}

    sonuc = {}
    for _, _, idx, _, mod, _ in araliklar:
        errs = list(item_hatalari[idx])
        if mod == "ispat" and item_sorry[idx]:
            errs.append("lean_warning:sorry")
        if rc != 0 and not errs and len(parca) == 1:
            errs.append(birlesik.strip()[:240] or f"lean_rc_{rc}")
        sonuc[idx] = (len(errs) == 0, errs[:5])
    return sonuc


def satir_al(rec: dict) -> tuple[str, str, str, str]:
    rid = str(rec.get("id", "?"))
    mod = rec.get("mod") or rec.get("meta", {}).get("mod", "ifade")
    if "girdi" in rec and "cikti" in rec:
        return rid, mod, rec["girdi"], rec["cikti"]
    msgs = rec.get("messages", [])
    u = next((m["content"] for m in msgs if m["role"] == "user"), "")
    a = next((m["content"] for m in msgs if m["role"] == "assistant"), "")
    return rid, mod, u, a


def lean_toplu_derle(
    kayitlar: list[dict],
    workers: int = 4,
    chunk_size: int = 100,
    timeout: int = 180,
    verbose: bool = False,
) -> list[dict]:
    """Tüm kayıtları önce statik denetimden, geçenleri gerçek Lean 4 + Mathlib4 çekirdeğinden geçirir."""
    sonuclar: list[dict | None] = [None] * len(kayitlar)
    derlenecekler: list[tuple[int, str, str, str]] = []

    for idx, rec in enumerate(kayitlar):
        rid, mod, _, cikti = satir_al(rec)
        yapi_hatalari = yapi_denetle(cikti, mod)
        if yapi_hatalari:
            sonuclar[idx] = {"id": rid, "ok": False, "errors": yapi_hatalari}
        else:
            derlenecekler.append((idx, rid, mod, cikti))

    if not derlenecekler:
        return [s for s in sonuclar if s is not None]

    parcalar = [
        derlenecekler[i : i + chunk_size]
        for i in range(0, len(derlenecekler), chunk_size)
    ]

    tmp_kok = LEAN_PROJE / "tmp_check"
    tmp_kok.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="run_", dir=str(tmp_kok)))

    t0 = time.time()
    tamam = 0
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            fut_map = {
                ex.submit(_parca_derle, p, run_dir, f"p{pi:04d}", timeout): len(p)
                for pi, p in enumerate(parcalar)
            }
            for fut in concurrent.futures.as_completed(fut_map):
                res_map = fut.result()
                for idx, (ok, errs) in res_map.items():
                    rid = satir_al(kayitlar[idx])[0]
                    sonuclar[idx] = {"id": rid, "ok": ok, "errors": errs}
                tamam += fut_map[fut]
                if verbose:
                    print(
                        f"  [lean] {tamam}/{len(derlenecekler)} ({time.time() - t0:.1f}s)",
                        flush=True,
                    )
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)

    return [s for s in sonuclar if s is not None]


def ana_teorem_adi(kod: str) -> str | None:
    """Kod içindeki son theorem/lemma adını çıkarır (BEq+ eşlemesi için)."""
    adlar = re.findall(
        r"^\s*(?:@\[.*?\]\s*)*(?:noncomputable\s+|private\s+|protected\s+)?(?:theorem|lemma)\s+([A-Za-z_][A-Za-z0-9_']*)",
        yorumlari_temizle(kod),
        flags=re.M,
    )
    return adlar[-1] if adlar else None


def _beq_tek_parca(
    ciftler: list[tuple[str, str, str]],
    tmp_dir: Path,
    parca_id: str,
    timeout: int = 180,
) -> dict[str, bool | None]:
    """(id, pred, gold) çiftleri için Lean 4 çekirdeğinde BEq+ (P_pred ↔ P_gold) testi."""
    satirlar = [
        "import Mathlib",
        "",
        "syntax \"_mz_beq\" ident ident : command",
        "macro_rules",
        "  | `(_mz_beq $p $g) => `(",
        "    theorem _beq_check : (type_of% @$p) ↔ (type_of% @$g) := by",
        "      first",
        "      | exact Iff.rfl",
        "      | tauto",
        "      | (constructor <;> intro h <;> first | exact h | (intros; first | exact h _ | exact h _ _ | exact h _ _ _ | exact h _ _ _ _ | grind | aesop | omega | linarith | nlinarith | ring | norm_num | positivity | simp_all | tauto))",
        "      | (simp only [ge_iff_le, gt_iff_lt]; first | exact Iff.rfl | tauto | aesop | grind)",
        "  )",
        "",
    ]
    araliklar: list[tuple[int, int, str]] = []
    cur = len(satirlar) + 1
    sonuc: dict[str, bool | None] = {}

    for k, (cid, pred, gold) in enumerate(ciftler):
        p_ad = ana_teorem_adi(pred)
        g_ad = ana_teorem_adi(gold)
        if not p_ad or not g_ad:
            sonuc[cid] = None
            continue
        ns_p = f"_BeqP_{parca_id}_{k}"
        ns_g = f"_BeqG_{parca_id}_{k}"
        ns_c = f"_BeqC_{parca_id}_{k}"
        blok = [
            f"namespace {ns_p}",
            *pred.strip().splitlines(),
            f"end {ns_p}",
            f"namespace {ns_g}",
            *gold.strip().splitlines(),
            f"end {ns_g}",
            f"namespace {ns_c}",
            f"theorem _check : (by exact @({ns_p}.{p_ad})) = (by exact @({ns_p}.{p_ad})) := rfl",
            f"end {ns_c}",
        ]
        # Daha temiz ve kesin BEq+ (type_of% yerine Lean 4 Meta komutu olmadan doğrudan
        # `have h : ...` yerine çekirdek tip karşılaştırması):
        blok = [
            f"namespace {ns_p}",
            *pred.strip().splitlines(),
            f"end {ns_p}",
            f"namespace {ns_g}",
            *gold.strip().splitlines(),
            f"end {ns_g}",
            f"namespace {ns_c}",
            "open Lean Elab Command Meta in",
            f"run_cmd liftTermElabM do",
            f"  let tp ← inferType (← mkConstWithLevelParams `{ns_p}.{p_ad})",
            f"  let tg ← inferType (← mkConstWithLevelParams `{ns_g}.{g_ad})",
            f"  if ← isDefEq tp tg then return ()",
            f"  let iffGoal ← mkAppM ``Iff #[tp, tg]",
            f"  let mvar ← mkFreshExprMVar iffGoal",
            f"  let tacticStx ← `(tactic| first | exact Iff.rfl | tauto | aesop | grind | (simp only [ge_iff_le, gt_iff_lt] <;> first | exact Iff.rfl | tauto | aesop | grind))",
            f"  let remaining ← Tactic.run mvar.mvarId! (Tactic.evalTactic tacticStx)",
            f"  if !remaining.isEmpty then throwError \"BEQ_FAIL\"",
            f"end {ns_c}",
            "",
        ]
        bas = cur
        satirlar.extend(blok)
        son = bas + len(blok) - 1
        araliklar.append((bas, son, cid))
        cur = son + 1

    if not araliklar:
        return sonuc

    # Üstteki kullanılmayan macro yerine temiz başlık:
    temiz_bas = ["import Mathlib", ""]
    offset = len(satirlar) - sum(son - bas + 1 for bas, son, _ in araliklar)
    govde = satirlar[offset:]
    dosya_metni = "\n".join(temiz_bas + govde) + "\n"
    yeni_araliklar = []
    shift = offset - len(temiz_bas)
    for bas, son, cid in araliklar:
        yeni_araliklar.append((bas - shift, son - shift, cid))

    lean_dosya = tmp_dir / f"beq_{parca_id}.lean"
    lean_dosya.write_text(dosya_metni, encoding="utf-8", newline="\n")
    try:
        _, out, err = _calistir_lean_dosyasi(lean_dosya, timeout=timeout)
    except subprocess.TimeoutExpired:
        for _, _, cid in yeni_araliklar:
            sonuc[cid] = False
        return sonuc
    finally:
        lean_dosya.unlink(missing_ok=True)

    birlesik = "\n".join(x for x in (out, err) if x)
    hatali_cid: set[str] = set()
    for line in birlesik.splitlines():
        m = LEAN_DIAG_RE.match(line)
        if not m or m.group(3) != "error":
            continue
        ln = int(m.group(1))
        for bas, son, cid in yeni_araliklar:
            if bas <= ln <= son:
                hatali_cid.add(cid)
                break

    for _, _, cid in yeni_araliklar:
        sonuc[cid] = cid not in hatali_cid
    return sonuc


def beq_toplu_kontrol(
    ciftler: list[tuple[str, str, str]],
    workers: int = 4,
    chunk_size: int = 25,
    timeout: int = 180,
) -> dict[str, bool | None]:
    """Derlenen (id, pred, gold) çiftleri için toplu BEq+ anlamsal denklik kontrolü."""
    if not ciftler or not lean_hazir_mi():
        return {}
    parcalar = [ciftler[i : i + chunk_size] for i in range(0, len(ciftler), chunk_size)]
    tmp_kok = LEAN_PROJE / "tmp_check"
    tmp_kok.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="beq_", dir=str(tmp_kok)))
    sonuc: dict[str, bool | None] = {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = [
                ex.submit(_beq_tek_parca, p, run_dir, f"b{i:03d}", timeout)
                for i, p in enumerate(parcalar)
            ]
            for fut in concurrent.futures.as_completed(futs):
                sonuc.update(fut.result())
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)
    return sonuc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dosya", help="Doğrulanacak JSONL dosyası")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--chunk-size", type=int, default=100)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--rapor", default=None)
    args = ap.parse_args()

    yol = Path(args.dosya)
    kayitlar = [json.loads(s) for s in open(yol, encoding="utf-8-sig") if s.strip()]
    t0 = time.time()
    sonuclar = lean_toplu_derle(
        kayitlar,
        workers=args.workers,
        chunk_size=args.chunk_size,
        timeout=args.timeout,
        verbose=True,
    )
    hatali = [s for s in sonuclar if not s["ok"]]
    ozet = {
        "dosya": str(yol),
        "toplam": len(kayitlar),
        "gecen": len(kayitlar) - len(hatali),
        "hatali": len(hatali),
        "sure_sn": round(time.time() - t0, 1),
        "ilk_hatalar": hatali[:20],
    }
    if args.rapor:
        Path(args.rapor).write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in ozet.items() if k != "ilk_hatalar"}, ensure_ascii=False, indent=2))
    if hatali:
        print(f"\n[HATA] {len(hatali)} kayıt Lean 4 doğrulamasından geçemedi (ilk 10):")
        for h in hatali[:10]:
            print(f"  {h['id']}: {'; '.join(h['errors'])}")
        sys.exit(1)
    print("\n[TEMIZ] Tüm kayıtlar gerçek Lean 4 + Mathlib4 çekirdeğinden geçti.")


if __name__ == "__main__":
    main()
