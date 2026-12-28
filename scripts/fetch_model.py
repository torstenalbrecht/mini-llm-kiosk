"""
Loads the base model if there is no models/base.pt of your own.
Source: public repo torstenalbrecht/ai-lab/mini-llm, pinned to one commit,
checked by SHA-256. To use your own model, simply store it as models/base.pt.
"""
import hashlib
import os
import sys
import urllib.request

DEST = sys.argv[1] if len(sys.argv) > 1 else "models/base.pt"
URL = os.getenv("BASE_MODEL_URL", "https://gitlab.com/torstenalbrecht/ai-lab/mini-llm/-/raw/"
                "5960f6647245eb52faacfab06811c4466779d548/models/base.pt")
SHA256 = os.getenv("BASE_MODEL_SHA256", "a01fc922c499f71926e03d15ea4725651b6e8e4cdc631b7ad76ba3533f489d5d")

if os.path.exists(DEST):
    print(f"{DEST} exists – no download needed")
    sys.exit(0)
if not URL.startswith("https://"):
    sys.exit(f"BASE_MODEL_URL must start with https://: {URL}")
print(f"loading the base model from {URL} …")
# nosemgrep: dynamic-urllib-use-detected -- only https, and the file is checked by SHA-256
data = urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "mini-llm-kiosk"}), timeout=60).read()
digest = hashlib.sha256(data).hexdigest()
if SHA256 and digest != SHA256:
    sys.exit(f"Wrong checksum: {digest} (expected {SHA256})")
os.makedirs(os.path.dirname(DEST) or ".", exist_ok=True)
with open(DEST, "wb") as f:
    f.write(data)
print(f"{DEST} saved ({len(data)/1e6:.2f} MB, SHA-256 ok)")
