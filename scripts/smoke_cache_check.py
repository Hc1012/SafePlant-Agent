"""Two-call prompt-cache smoke check (run once, before dev/validation).

Makes two IDENTICAL requests: the first writes the 5-minute ephemeral prefix
cache (tools + system + six examples), the second must READ it. Prints the token
breakdown for both and confirms the cache hit. Requires ANTHROPIC_API_KEY.

    python scripts/smoke_cache_check.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safeplant.llm_diagnose.bundle import build_bundle
from safeplant.llm_diagnose.client import smoke_cache_check, APIUnavailable

try:
    b = build_bundle(ROOT / "out/dataset/train")
    r = smoke_cache_check(b)
except APIUnavailable as e:
    sys.exit(f"API UNAVAILABLE: {e}")

print(f"model requested/returned: {r['requested_model']} / {r['returned_model']}")
print(f"call 1 (cache write): {r['call1_usage']}")
print(f"call 2 (cache read) : {r['call2_usage']}")
print(f"cache written on first call: {r['cache_written_on_first']}")
print(f"CACHE HIT on second call:    {r['cache_hit_on_second']}")
if r["cache_hit_on_second"]:
    print("OK: prompt caching is active on the repeated prefix.")
else:
    print("WARNING: no cache read on the identical second call — caching NOT "
          "active (check that the prefix exceeds the model's minimum cacheable "
          "size, and that cache_control is accepted).")
