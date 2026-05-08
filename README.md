# Mobile Trade Journal

A mobile-optimized version of the Trading Dashboard journal. Runs as a Progressive Web App (PWA) — install to your phone's home screen and use it like a native app, fully offline.

## Files

| File | Purpose |
|---|---|
| `mobile.html` | The mobile dashboard app |
| `manifest.json` | PWA manifest (enables "Add to Home Screen") |
| `sw.js` | Service worker for offline support |
| `serve_dashboard.py` | Local Python HTTP server |
| `generate_report.py` | Markdown report generator |

## Getting started

```bash
python3 serve_dashboard.py
```

Open the served URL on your phone (same Wi-Fi network) and use Safari/Chrome's "Add to Home Screen" option to install it.

## Pairs with

The full desktop version: [TradingDashboard-Framework](https://github.com/SeijiUrano/TradingDashboard-Framework)

## License

Personal use. Adapt freely.
