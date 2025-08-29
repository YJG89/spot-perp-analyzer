
import streamlit as st
import requests
from typing import Dict, List, Tuple

st.set_page_config(page_title="Radar Spot vs Perp", page_icon="📊", layout="wide")

st.title("📊 Radar Spot vs Perp — análisis corto y largo plazo")
st.caption("Escribe: **invertir BTC ETH XRP** (o cualquier combinación). Fuente Spot: CoinGecko. Fuente Perp & funding: Binance Futures.")

# --- Helpers ---
COINGECKO_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "XRP": "ripple",
    "SOL": "solana",
    "XLM": "stellar",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "AVAX": "avalanche-2",
    "DOT": "polkadot",
    "LTC": "litecoin",
    "MATIC": "matic-network",
    "LINK": "chainlink",
    "ARB": "arbitrum",
    "OP": "optimism",
    "ATOM": "cosmos",
    "NEAR": "near",
    "ETC": "ethereum-classic",
    "BCH": "bitcoin-cash",
    "AAVE": "aave",
}

BINANCE_SYMBOL = {sym: f"{sym}USDT" for sym in COINGECKO_IDS.keys()}

def parse_input(s: str) -> List[str]:
    s = s.strip().upper()
    # expected formats: "invertir BTC ETH", "BTC ETH", etc.
    parts = s.replace("INVERTIR", "").replace(",", " ").split()
    out = []
    for p in parts:
        p = p.strip().upper()
        if p:
            out.append(p)
    # remove duplicates, keep order
    seen = set()
    ordered = []
    for x in out:
        if x not in seen:
            ordered.append(x)
            seen.add(x)
    return ordered

# --- API calls ---
def fetch_spot_from_coingecko(symbols: List[str]) -> Dict[str, dict]:
    # Use /coins/markets for volume + change + price
    ids = [COINGECKO_IDS[s] for s in symbols if s in COINGECKO_IDS]
    if not ids:
        return {}
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": "usd",
        "ids": ",".join(ids),
        "order": "market_cap_desc",
        "per_page": len(ids),
        "page": 1,
        "sparkline": "false",
        "price_change_percentage": "24h"
    }
    r = requests.get(url, params=params, timeout=10)
    r.raise_for_status()
    data = r.json()
    out = {}
    for item in data:
        # map id back to ticker
        inv = {v:k for k,v in COINGECKO_IDS.items()}
        sym = inv.get(item["id"])
        if not sym: 
            continue
        out[sym] = {
            "price": float(item.get("current_price") or 0.0),
            "volume": float(item.get("total_volume") or 0.0),
            "change24": float(item.get("price_change_percentage_24h") or 0.0),
        }
    return out

def fetch_perp_from_binance(symbols: List[str]) -> Dict[str, dict]:
    out = {}
    for s in symbols:
        sym = BINANCE_SYMBOL.get(s)
        if not sym:
            continue
        # 24h ticker
        try:
            r = requests.get("https://fapi.binance.com/fapi/v1/ticker/24hr", params={"symbol": sym}, timeout=10)
            r.raise_for_status()
            t = r.json()
            price = float(t.get("lastPrice") or 0.0)
            volume = float(t.get("quoteVolume") or 0.0)  # quote volume in USDT
            change = float(t.get("priceChangePercent") or 0.0)
        except Exception:
            price, volume, change = None, None, None
        # funding (latest)
        funding = None
        try:
            fr = requests.get("https://fapi.binance.com/fapi/v1/fundingRate", params={"symbol": sym, "limit": 1}, timeout=10)
            fr.raise_for_status()
            arr = fr.json()
            if arr:
                funding = float(arr[0].get("fundingRate") or 0.0) * 100  # to percent
        except Exception:
            funding = None
        out[s] = {
            "price": price,
            "volume": volume,
            "change24": change,
            "funding": funding,  # percent per 8h
        }
    return out

# --- Analysis logic ---
def classify_basis(basis_pct: float) -> Tuple[str,str]:
    # basis_pct = (perp - spot)/spot * 100
    if basis_pct is None:
        return "⚪", "Sin datos de basis"
    if basis_pct >= 1.0:
        return "🔴", "Prima alta en Perp (posible sobrecompra)"
    if 0.0 < basis_pct < 1.0:
        return "🟡", "Prima ligera en Perp"
    if -0.5 <= basis_pct <= 0.0:
        return "🟡", "Descuento ligero o igualdad"
    if basis_pct < -0.5:
        return "🟢", "Descuento claro en Perp (miedo)"
    return "🟡", "Igualdad"

def classify_volume_ratio(ratio: float) -> Tuple[str,str]:
    if ratio is None:
        return "⚪", "Sin datos de volumen"
    if ratio >= 2.0:
        return "🔴", "Perp domina (mucha especulación)"
    if 1.2 <= ratio < 2.0:
        return "🟡", "Actividad moderada en Perp"
    return "🟢", "Volumen equilibrado/spot saludable"

def classify_trend(spot_ch: float, perp_ch: float) -> Tuple[str,str]:
    if spot_ch is None or perp_ch is None:
        return "⚪", "Sin datos de tendencia"
    avg = (spot_ch + perp_ch) / 2.0
    if avg <= -3.0:
        return "🔴", "Bajada fuerte 24h"
    if -3.0 < avg <= -1.0:
        return "🟡", "Bajada moderada 24h"
    if -1.0 < avg < 1.0:
        return "🟡", "Lateral / estable 24h"
    if 1.0 <= avg < 3.0:
        return "🟢", "Subida moderada 24h"
    return "🟢", "Subida fuerte 24h"

def short_term_action(basis_pct: float, vol_ratio: float, spot_ch: float, perp_ch: float, funding: float):
    # Heurística similar a la que usamos en las respuestas
    color, reason = "🟡", "Condición mixta"
    # if strong down and perp not overbought -> consider DCA
    avg = None
    if spot_ch is not None and perp_ch is not None:
        avg = (spot_ch + perp_ch) / 2.0
    if avg is not None and avg <= -3.0:
        if basis_pct is not None and basis_pct <= 0.5:
            color, act = "🟡", "Esperar confirmación o comprar escalonado"
        else:
            color, act = "🟡", "Esperar (posible continuidad de caída)"
    elif avg is not None and -3.0 < avg <= -1.0:
        if basis_pct is not None and basis_pct < 0:
            color, act = "🟢", "Comprar escalonado (miedo en Perp)"
        else:
            color, act = "🟡", "Esperar o comprar escalonado"
    elif avg is not None and -1.0 < avg < 1.0:
        if basis_pct is not None and basis_pct < -0.5:
            color, act = "🟢", "Comprar (descuento en Perp)"
        elif basis_pct is not None and basis_pct >= 1.0:
            color, act = "🔴", "Evitar compras: Perp sobrecalentado"
        else:
            color, act = "🟡", "Lateral: entrada pequeña si quieres"
    else:
        # rising
        if basis_pct is not None and basis_pct >= 1.0:
            color, act = "🟡", "Subida con prima alta: mejor esperar pullback"
        else:
            color, act = "🟢", "Comprar escalonado en tendencia"
    # funding consideration
    fund_note = None
    if funding is not None:
        if funding >= 0.05:
            fund_note = "Funding alto (largos pagan): posible corrección"
        elif funding <= -0.02:
            fund_note = "Funding negativo: ventaja para largos"
    if fund_note:
        act = f"{act} · {fund_note}"
    return color, act

def long_term_action(basis_pct: float, spot_ch: float, perp_ch: float):
    # Simple: if drop and basis not overheated -> accumulate; if big premium and recent rise -> wait; else hold
    if spot_ch is None or perp_ch is None or basis_pct is None:
        return "🟢", "Acumular ya (falta de datos precisa, estrategia DCA)"
    avg = (spot_ch + perp_ch) / 2.0
    if avg <= -1.0 and basis_pct < 1.0:
        return "🟢", "Acumular ya (corrección controlada)"
    if avg >= 2.0 and basis_pct >= 1.0:
        return "🟡", "Esperar (euforia y prima en Perp)"
    return "🔵", "Mantener (seguir plan DCA)"

def fmt_money(x):
    if x is None:
        return "—"
    # format large numbers as M/B
    try:
        x = float(x)
    except:
        return str(x)
    if x >= 1e9:
        return f"{x/1e9:.2f}B"
    if x >= 1e6:
        return f"{x/1e6:.2f}M"
    if x >= 1e3:
        return f"{x/1e3:.2f}K"
    return f"{x:.2f}"

# --- UI ---
query = st.text_input("Escribe aquí (ej.: invertir BTC ETH SOL):", value="invertir BTC")
tickers = parse_input(query)

if not tickers:
    st.info("Escribe **invertir** seguido de los tickers (por ejemplo: *invertir BTC ETH XRP*).")
    st.stop()

with st.spinner("Cargando datos en tiempo real..."):
    spot = fetch_spot_from_coingecko(tickers)
    perp = fetch_perp_from_binance(tickers)

for t in tickers:
    st.markdown(f"## {t}")
    s = spot.get(t, {})
    p = perp.get(t, {})
    sp_price, sp_vol, sp_ch = s.get("price"), s.get("volume"), s.get("change24")
    pp_price, pp_vol, pp_ch, pp_funding = p.get("price"), p.get("volume"), p.get("change24"), p.get("funding")

    # compute basis and ratios
    basis_pct = None
    vol_ratio = None
    if sp_price and pp_price:
        try:
            basis_pct = (pp_price - sp_price) / sp_price * 100.0
        except ZeroDivisionError:
            basis_pct = None
    if sp_vol and pp_vol:
        try:
            vol_ratio = pp_vol / sp_vol
        except ZeroDivisionError:
            vol_ratio = None

    col1, col2, col3 = st.columns(3)
    with col1:
        st.subheader("Perp")
        st.metric("Precio (USD)", f"{pp_price:.4f}" if pp_price else "—", delta=f"{pp_ch:.2f}%" if pp_ch is not None else None)
        st.write(f"Volumen 24h: **{fmt_money(pp_vol)}**")
        st.write(f"Funding 8h: **{pp_funding:.3f}%**" if pp_funding is not None else "Funding 8h: —")
    with col2:
        st.subheader("Spot")
        st.metric("Precio (USD)", f"{sp_price:.4f}" if sp_price else "—", delta=f"{sp_ch:.2f}%" if sp_ch is not None else None)
        st.write(f"Volumen 24h: **{fmt_money(sp_vol)}**")
    with col3:
        st.subheader("Comparativa")
        if basis_pct is not None:
            st.write(f"Basis (Perp-Spot): **{basis_pct:.2f}%**")
        else:
            st.write("Basis: —")
        if vol_ratio is not None:
            st.write(f"Volumen Perp/Spot: **{vol_ratio:.2f}x**")
        else:
            st.write("Volumen Perp/Spot: —")

    # Visual map
    b_icon, b_text = classify_basis(basis_pct)
    v_icon, v_text = classify_volume_ratio(vol_ratio)
    tr_icon, tr_text = classify_trend(sp_ch, pp_ch)

    st.markdown("### Mapa visual")
    st.markdown(f"- **Precio Perp vs Spot:** {b_icon} {b_text}")
    st.markdown(f"- **Volumen Perp vs Spot:** {v_icon} {v_text}")
    st.markdown(f"- **Tendencia 24h (Spot/Perp):** {tr_icon} {tr_text}")

    # Actions
    st.markdown("### Acciones sugeridas")
    st.write("**Corto/medio plazo:**")
    s_icon, s_act = short_term_action(basis_pct, vol_ratio, sp_ch, pp_ch, pp_funding)
    st.markdown(f"{s_icon} {s_act}")

    st.write("**Largo plazo (10-15 años):**")
    l_icon, l_act = long_term_action(basis_pct, sp_ch, pp_ch)
    st.markdown(f"{l_icon} {l_act}")

    st.divider()

st.caption("Aviso: Esto no es asesoramiento financiero. Utiliza gestión de riesgo y DCA para horizontes largos.")
