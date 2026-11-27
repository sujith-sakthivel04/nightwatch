"""python scripts/list_gemini_models.py  -> prints the model names YOUR key can call (never prints the key)."""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nightwatch.agent.provider import load_dotenv
load_dotenv()
key = os.environ.get("GEMINI_API_KEY")
if not key:
    sys.exit("GEMINI_API_KEY is empty: paste it into .env and save")
req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", headers={"x-goog-api-key": key})
try:
    doc = json.load(urllib.request.urlopen(req, timeout=30))
except Exception as e:                                   # never echo the request (it holds the key)
    sys.exit(f"request failed: {type(e).__name__}: {getattr(e, 'code', '')}")
names = sorted(m["name"].removeprefix("models/") for m in doc.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", []))
print("\n".join(names))
