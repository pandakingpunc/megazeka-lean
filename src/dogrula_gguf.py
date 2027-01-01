"""Megazeka-Lean yerel RTX 4060 GGUF canlı parity ve hız doğrulaması (llama-server).

Kullanım:
  .venv\\Scripts\\python.exe src/dogrula_gguf.py --gguf models/gguf/megazeka-lean-v1-q4_k_m.gguf --llama-server <yol>
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "src"))
from ortak import mesajlar  # noqa: E402


def bekle_saglik(url: str, timeout: int = 120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        time.sleep(1.0)
    raise RuntimeError(f"llama-server {timeout}s icinde hazir olmadi: {url}")


def istek_gonder(url: str, msgs: list[dict], max_tokens: int = 768) -> tuple[str, int, float]:
    body = json.dumps(
        {
            "messages": msgs,
            "temperature": 0.0,
            "top_p": 1.0,
            "max_tokens": max_tokens,
            "stop": ["<|im_end|>", "\nuser\n"],
            "chat_template_kwargs": {"enable_thinking": False},
        }
    ).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read().decode("utf-8"))
    dt = time.time() - t0
    icerik = data["choices"][0]["message"]["content"] or ""
    toks = int(data.get("usage", {}).get("completion_tokens", 0))
    return icerik.strip(), toks, dt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gguf", required=True)
    ap.add_argument("--llama-server", required=True)
    ap.add_argument("--kume", default="eval/kor_test.jsonl")
    ap.add_argument("--tahmin", default="reports/tahmin-gguf-q4km-kor.jsonl")
    ap.add_argument("--rapor", default="reports/olcum-gguf-q4km-kor-lean.json")
    ap.add_argument("--port", type=int, default=18422)
    ap.add_argument("--ctx", type=int, default=4096)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    cmd = [
        args.llama_server,
        "-m", str(Path(args.gguf).resolve()),
        "--host", "127.0.0.1",
        "--port", str(args.port),
        "--jinja",
        "-ngl", "99",
        "-c", str(args.ctx),
        "--reasoning-budget", "0",
    ]
    print("[gguf-test] baslatiliyor:", " ".join(cmd), flush=True)
    srv = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        base = f"http://127.0.0.1:{args.port}"
        bekle_saglik(f"{base}/health", timeout=120)
        print("[gguf-test] llama-server hazir.", flush=True)

        kume = [json.loads(s) for s in open(KOK / args.kume, encoding="utf-8-sig") if s.strip()]
        tahmin_yol = KOK / args.tahmin
        tahmin_yol.parent.mkdir(parents=True, exist_ok=True)

        toplam_tok = 0
        toplam_sn = 0.0
        t_genel = time.time()
        with open(tahmin_yol, "w", encoding="utf-8", newline="\n") as f:
            for idx, r in enumerate(kume, 1):
                ciplak = bool(r.get("ciplak", False))
                msgs = mesajlar(r["girdi"], mod=r.get("mod", "ifade"), yonerge=not ciplak)
                cikti, toks, dt = istek_gonder(f"{base}/v1/chat/completions", msgs)
                toplam_tok += toks
                toplam_sn += dt
                f.write(json.dumps({"id": r["id"], "cikti": cikti}, ensure_ascii=False) + "\n")
                if idx % 25 == 0 or idx == len(kume):
                    tps = toplam_tok / toplam_sn if toplam_sn > 0 else 0.0
                    print(f"  {idx}/{len(kume)} · {time.time()-t_genel:.1f}s · ort {tps:.1f} tok/sn", flush=True)

        tps = toplam_tok / toplam_sn if toplam_sn > 0 else 0.0
        print(f"[gguf-test] toplam {len(kume)} ornek, {toplam_tok} token, {toplam_sn:.1f}s ({tps:.1f} tok/sn)", flush=True)
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=10)
        except Exception:
            srv.kill()

    proc = subprocess.run(
        [
            sys.executable,
            str(KOK / "src" / "olc.py"),
            "--kume", str(KOK / args.kume),
            "--tahmin", str(KOK / args.tahmin),
            "--rapor", str(KOK / args.rapor),
            "--workers", str(args.workers),
        ],
        cwd=str(KOK),
    )
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
