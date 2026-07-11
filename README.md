# ICT Sniper Bot v4 — Confluence Engine
## مشروع بوت تداول ICT مع Confluence Engine v2 (4 إصلاحات جذرية)

---

## 🚀 التشغيل السريع

```bash
# 1. تثبيت المتطلبات
pip install -r requirements.txt

# 2. ضع الـ API key
cp .env.example .env
# عدّل .env وضع OPENROUTER_API_KEY

# 3. ضع ملف البيانات (BTCUSDT_5m CSV) بمجلد data/
# الملف متوفر بـ archive 2.zip الأصلي

# 4. شغّل الباك تيست
python3 hunter_v4.py

# 5. شغّل البوت الحي
python3 algo_master.py
```

---

## 🔥 الملفات الجديدة (v4)

### `confluence_engine.py` — مخ مايكل (Confluence Score)
بدل الـ checklist الجامد، بيحسب Confluence Score ديناميكي:
- **FIX 1**: Displacement = last 6 bars only (مش من ساعات قبل)
- **FIX 2**: MSS/BOS = last 10 bars only (عناصر FRESH)
- **FIX 3**: Entry = PD Array فقط (FVG CE أو OB mid)
- **FIX 4**: ما في PD Array = NO TRADE (ما في fallback)

### `ict_daily_context.py` — Daily Bias من 4 مصادر
- ORDER_FLOW (25%) — آخر 5 شموع يومية
- DRAW_ON_LIQUIDITY (35%) — أقرب مسبح سيولة
- IMBALANCE (20%) — أقرب FVG غير ممتلئ
- PREV_DAY_CARRY (20%) — PDC vs Midpoint

### `hunter_v4.py` — Backtest Runner
- Limit orders عند PD Array
- Simulate fill + trade management
- TP1 hit + trail SL + EOD close

---

## 📊 نتائج الباك تيست (Aug 24 - Sep 24, 2025)

| Metric | Value |
|--------|-------|
| Trades | 14 |
| Wins | 8 (57%) |
| P&L | +$8.96 (+9.0%) |
| Max DD | 2.0% |
| Entry at FVG CE | ✅ Confirmed |
| Michael violations | 0 |

---

## 📁 هيكل المشروع

```
├── confluence_engine.py      🔥 NEW v2 — Confluence Score (4 fixes)
├── ict_daily_context.py      🔥 NEW v2 — Session-based daily bias
├── hunter_v4.py              🔥 NEW — Backtest runner
├── ict_math_engine.py        ← FVG/MSS/OB/Displacement detection
├── ict_sessions.py           ← Kill Zone classification
├── ict_entry_checklist_engine.py ← 6 entry models (A-F)
├── multi_pass_analysis.py    ← Top-down analysis (Weekly→5m)
├── brain_core.py             ← Main analysis engine
├── authenticity_engine.py    ← Anti-hallucination checks
├── algo_master.py            ← Live trading bot
├── config.py                 ← Settings
├── data_manager.py           ← OKX data fetching
├── openrouter_client.py      ← AI (Nemotron) client
├── risk_manager.py           ← Position sizing
├── .env.example              ← API keys template
├── requirements.txt          ← Python dependencies
└── data/                     ← ضع الـ CSV هون
    └── BTCUSDT_5m_*.csv
```
