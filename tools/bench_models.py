"""Download (if needed) and benchmark offline models on sample game lines. Usage: bench_models.py ID [ID...] [--dst en]"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from livelang import models  # noqa: E402

TEXTS = [
    "残り2体", "スキル使用", "このイベントをスキップしますか？",
    "あ、はい。……壁に手をつけて、どうするのですか？",
    "ヤガ市民……唯一の希望は、あの方が起きないことを祈るだけだ。",
    "殺戮猟兵め、殺戮猟兵の狗どもめ！",
    "選定の剣 EX Lv.10 味方単体のArtsカード性能をアップ[Lv.10](3ターン)&無敵状態を付与(1ターン)",
    "夜とはいえ、賑わいはある。パツシィ君がいるなら、上手く情報を仕入れることができたが。",
]
args = [a for a in sys.argv[1:] if not a.startswith("--")]
dst = sys.argv[sys.argv.index("--dst") + 1] if "--dst" in sys.argv else "en"
args = [a for a in args if a != dst]
for mid in args:
    spec = models.spec_by_id(mid)
    if not models.is_installed(spec):
        t = time.time()
        models.download(spec, lambda f: None, threading.Event())
        print(f"## {mid}: downloaded in {time.time()-t:.0f}s", flush=True)
    tr = models.OfflineTranslator(lambda m=mid: m)
    t = time.time()
    tr.translate_many(TEXTS[:1], "ja", dst)
    load = time.time() - t
    t = time.time()
    out = tr.translate_many(TEXTS, "ja", dst)
    per = (time.time() - t) / len(TEXTS) * 1000
    print(f"## {mid} -> {dst}: load {load:.1f}s, {per:.0f} ms/line", flush=True)
    for a, b in zip(TEXTS, out):
        print(f"   {a}\n      => {b}", flush=True)
