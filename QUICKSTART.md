# Quick start

```bash
python -m venv .venv
.venv/Scripts/activate              # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

python main.py                      # fetch deals for postcode 12487
python main.py 50667                # … or for another postcode
python -m http.server 8000 -d docs  # open http://localhost:8000
```

Other commands:

| Command | What it does |
|---|---|
| `python main.py --stores rewe kaufland` | refresh only these stores, keep the others |
| `python main.py --no-archive` | don't write `output/vegan_deals_<date>.json/.csv` |
| `python main.py -v` | debug logging |
| `python -m pytest -q` | run the vegan-matcher tests |
| `python verify_pwa.py` | check the PWA files before deploying |

Deployment, store notes and the classification rules are in [README.md](README.md).
