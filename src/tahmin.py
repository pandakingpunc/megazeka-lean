"""Megazeka-Lean toplu tahmin betiği (Colab L4 / CUDA).

Taban model veya eğitilmiş LoRA adaptörüyle kör test / iç test kümeleri üzerinde
enable_thinking=False ve greedy (do_sample=False) ile Lean 4 tahmini üretir.
<|im_end|> stop-token düzeltmesi dahildir.

Kullanım:
  python -X utf8 src/tahmin.py --model unsloth/Qwen3.5-4B --kume eval/kor_test.jsonl --cikti reports/tahmin-taban-kor.jsonl
  python -X utf8 src/tahmin.py --model models/v1-q35-4b --kume eval/kor_test.jsonl --cikti reports/tahmin-v1-kor.jsonl
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import mesajlar  # noqa: E402


def kume_oku(yol: str, zorla_ciplak: bool = False):
    for s in open(yol, encoding="utf-8-sig"):
        if not s.strip():
            continue
        r = json.loads(s)
        if "messages" in r:
            m = [x for x in r["messages"] if x["role"] != "assistant"]
            if zorla_ciplak:
                m = [x for x in m if x["role"] != "system"]
            yield str(r.get("id") or r["meta"]["id"]), m
        else:
            ciplak = zorla_ciplak or bool(r.get("ciplak", False))
            m = mesajlar(r["girdi"], mod=r.get("mod", "ifade"), yonerge=not ciplak)
            yield str(r["id"]), m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--kume", required=True)
    ap.add_argument("--cikti", required=True)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--max-yeni", type=int, default=768)
    ap.add_argument("--ciplak", action="store_true")
    a = ap.parse_args()

    import torch
    from unsloth import FastLanguageModel

    model, tok = FastLanguageModel.from_pretrained(a.model, max_seq_length=2048, load_in_4bit=True)
    tok = getattr(tok, "tokenizer", tok)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    FastLanguageModel.for_inference(model)

    isler = list(kume_oku(a.kume, zorla_ciplak=a.ciplak))
    bitti = set()
    if os.path.exists(a.cikti):
        bitti = {str(json.loads(s)["id"]) for s in open(a.cikti, encoding="utf-8-sig") if s.strip()}
    isler = [i for i in isler if i[0] not in bitti]
    print(f"[tahmin] {len(isler)} girdi ({len(bitti)} onceden bitmis)", flush=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.cikti)), exist_ok=True)
    t0 = time.time()
    eos_ids = [tok.eos_token_id] if tok.eos_token_id is not None else []
    im_end = tok.convert_tokens_to_ids("<|im_end|>")
    if isinstance(im_end, int) and im_end >= 0 and im_end not in eos_ids:
        eos_ids.append(im_end)

    with open(a.cikti, "a", encoding="utf-8", newline="\n") as f:
        for b in range(0, len(isler), a.batch):
            parti = isler[b : b + a.batch]
            metinler = [
                tok.apply_chat_template(m, tokenize=False, add_generation_prompt=True, enable_thinking=False)
                for _, m in parti
            ]
            girdi = tok(metinler, return_tensors="pt", padding=True, add_special_tokens=False).to("cuda")
            with torch.no_grad():
                cikti = model.generate(**girdi, max_new_tokens=a.max_yeni, do_sample=False, eos_token_id=eos_ids)
            for (iid, _), c in zip(parti, cikti):
                yazi = tok.decode(c[girdi["input_ids"].shape[1] :], skip_special_tokens=True).strip()
                f.write(json.dumps({"id": iid, "cikti": yazi}, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
            print(f"  {b + len(parti)}/{len(isler)} · {time.time() - t0:.0f} sn", flush=True)


if __name__ == "__main__":
    main()
