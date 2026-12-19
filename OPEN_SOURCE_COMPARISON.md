# marketdata — Open-Source Comparison & Adoption Plan

**Project**: marketdata (WRITE pipeline: 36 CronJobs → TimescaleDB → Grafana/Telegram/marketview)

---

## ✅ ADOPT NOW

| Tool | Why | Integration Point |
|------|-----|-------------------|
| **OpenBB SDK** | Read-only client; TimescaleDB native; Python SDK; provider abstraction | `pipx install openbb` on admin workstation/pi1; `/openbb` Telegram command via `stocks.py`; direct TimescaleDB access |
| **OpenBB Terminal** | Interactive UI; no k3s deployment needed | `pipx install openbb` on admin workstation/pi1 |
| **vectorbt** | Python-native vectorized backtesting; TimescaleDB-ready; replaces backtrader | Backtesting engine for strategy validation |
| **pandas-ta** | Pure Python indicators (130+); drop TA-Lib C dep | Replace TA-Lib in all indicator calculations |
| **Kronos** | Candlestick transformer (~50MB ONNX); runs on TX2 CPU microservice | Deploy ONNX on TX2 CPU → next-candle prediction microservice |

---

## ⏳ EVALUATE LATER

| Tool | When | Condition |
|------|------|-----------|
| **QuantLib** | If derivatives/options pricing needed | Only for options/futures pricing |

---

## ❌ SKIP / REPLACE

| Tool | Action | Reason |
|------|--------|--------|
| **OpenStock** | SKIP | Duplicates marketview; Node.js >1GB, no ARM64, TradingView CDN lock-in |
| **Fincept** | SKIP | SourceForge, unknown maintenance, likely .NET |
| **FinRobot** | SKIP | Replaces LangGraph; no factcheck/human gate; SourceForge risk |
| **FinGPT** | SKIP | Model-centric; real-time feeds = write risk; SourceForge |
| **Kronos (core)** | SKIP | SourceForge; wrong layer (price prediction) |
| **backtrader** | REPLACE → vectorbt | Unmaintained |
| **TA-Lib** | REPLACE → pandas-ta | C-dep; pandas-ta is pure Python |
| **yfinance (prod)** | REPLACE → Polygon.io/Bloomberg | No SLA, unreliable scraper |

---

## 📋 6-Week Sprint Plan

| Week | Action |
|------|--------|
| **1** | `pipx install openbb` on admin workstation → configure TimescaleDB (read-only) |
| **2** | Add `/openbb` command to Telegram bot via `stocks.py` |
| **3** | Deploy **Kronos** ONNX on TX2 CPU → next-candle prediction microservice |
| **4** | Replace `yfinance` in `data/fetch_data.py` with OpenBB providers + TimescaleDB |
| **5** | Migrate `backtrader` → `vectorbt` in backtest scripts |
| **6** | Migrate `TA-Lib` → `pandas-ta` |

---

## 🔧 Critical Gaps (You Must Build 100%)

| Layer | Must Build |
|-------|------------|
| **Observability** | Prometheus + Grafana + Alertmanager + data freshness probes |
| **Deployment/DR** | ArgoCD + Velero + pgBackRest (TimescaleDB) |
| **Health Probes** | liveness/readiness/startup + data freshness + synthetic transactions |
| **Data Provider** | Replace yfinance → Polygon.io / Bloomberg / Refinitiv |

---

## 🔗 Repos to Reference

| Repo | URL | Purpose |
|------|-----|---------|
| OpenBB | https://github.com/OpenBB-finance/OpenBBTerminal | Core terminal + SDK |
| vectorbt | https://github.com/polakowo/vectorbt | Backtesting |
| pandas-ta | https://github.com/twopirllc/pandas-ta | Indicators |
| Kronos | https://github.com/NVIDIA/Kronos | ML prediction |

---

*This document is for the marketdata project agent. See ARCHITECTURE_COMPARISON.md for full cross-project analysis.*