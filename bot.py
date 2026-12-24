"""Bot SIMULADO BTC/ETH (nunca envia ordenes reales).
Instalar:  pip install ccxt pandas
Probar:    python bot.py backtest
Simular:   python bot.py simular   (dejar abierto; Ctrl+C para parar)
"""
import sys, time
import pandas as pd

EXCHANGE, SYMBOLS, TF = "binance", ["BTC/USDT", "ETH/USDT", "PAXG/USDT"], "4h"
ESTRATEGIA = "Actual"   # Actual, MACD, Bollinger o Volumen
CAPITAL = 10_000          # dinero ficticio, se reparte entre las monedas
RIESGO = 0.005            # 0,5 % por operacion
LIMITE_DIA, LIMITE_TOTAL = 0.02, 0.15   # perdidas que frenan nuevas compras
COSTE = 0.0015            # comision + deslizamiento por lado
BLOQUEO = pd.Timedelta(hours=4)         # antes y despues de cada noticia

def eventos():
    try:
        e = pd.read_csv("eventos.csv", comment="#")
        return list(pd.to_datetime(e["fecha_utc"], utc=True))
    except FileNotFoundError:
        return []

def descargar(ex, sym, desde):
    filas, since = [], int(desde.timestamp() * 1000)
    while True:
        lote = ex.fetch_ohlcv(sym, TF, since=since, limit=1000)
        if not lote: break
        filas += lote
        since = lote[-1][0] + 1
        if len(lote) < 2: break
    df = pd.DataFrame(filas, columns=["t", "o", "h", "l", "c", "v"])
    df["t"] = pd.to_datetime(df["t"], unit="ms", utc=True)
    return df.iloc[:-1].reset_index(drop=True)   # quita la vela sin cerrar

def indicadores(d):
    d = d.copy()
    ema = lambda n: d.c.ewm(span=n, adjust=False).mean()
    cambio = d.c.diff()
    sube = cambio.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    baja = (-cambio.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rsi = 100 - 100 / (1 + sube / baja)
    prev = d.c.shift()
    tr = pd.concat([d.h - d.l, (d.h - prev).abs(), (d.l - prev).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1/14, adjust=False).mean()
    e20, e50, e200 = ema(20), ema(50), ema(200)
    cruce = (e20 > e50) & (e20.shift() <= e50.shift())        # tendencia
    ruptura = d.c > d.h.rolling(20).max().shift()             # ruptura
    rebote = (rsi > 35) & (rsi.shift() <= 35)                 # reversion
    d["senal"] = (d.c > e200) & (cruce | ruptura | rebote)
    d["motivo"] = ""
    for nombre, s in (("Rebote", rebote), ("Ruptura", ruptura), ("Tendencia", cruce)):
        d.loc[s, "motivo"] = nombre
    if ESTRATEGIA != "Actual":
        macd = ema(12) - ema(26)
        linea = macd.ewm(span=9, adjust=False).mean()
        banda = d.c.rolling(20).mean() - 2 * d.c.rolling(20).std()
        otras = {
            "MACD": (macd > linea) & (macd.shift() <= linea.shift()),
            "Bollinger": (d.c > banda) & (d.c.shift() <= banda.shift()),
            "Volumen": d.senal & (d.v > 1.5 * d.v.rolling(20).mean().shift()),
        }
        d["senal"] = (d.c > e200) & otras[ESTRATEGIA]
        d["motivo"] = ESTRATEGIA
    return d

def simular(d, capital, ev, inicio, curva=None, estado=None):
    d = indicadores(d)
    caja, qty, stop, pico, dia, ops = capital, 0.0, 0.0, capital, None, []
    for i in range(200, len(d)):
        v, a = d.iloc[i], d.iloc[i-1]     # decide con la vela anterior
        if v.t < inicio: continue
        valor = caja + qty * v.o
        pico = max(pico, valor)
        if v.t.date() != dia: dia, valor_dia = v.t.date(), valor
        frenado = valor < valor_dia * (1 - LIMITE_DIA) or valor < pico * (1 - LIMITE_TOTAL)
        noticia = any(abs(v.t - e) <= BLOQUEO for e in ev)
        if qty == 0 and a.senal and not frenado and not noticia:
            dist = 2 * a.atr
            qty = min(valor * RIESGO / dist, caja / (v.o * (1 + COSTE)))
            caja -= qty * v.o * (1 + COSTE)
            stop = v.o - dist
            ops.append((v.t, "COMPRA", v.o))
        if qty > 0:
            if v.l <= stop:
                precio = min(stop, v.o)
                caja += qty * precio * (1 - COSTE)
                qty = 0.0
                ops.append((v.t, "VENTA", precio))
            else:
                stop = max(stop, v.c - 3 * v.atr)   # el stop solo sube
        if curva is not None:
            curva.append((v.t, caja + qty * v.c))
        if estado is not None:
            estado.update(dentro=qty > 0, stop=stop, precio=v.c)
    return caja + qty * d.c.iloc[-1], ops

def main(modo):
    import ccxt
    ex = getattr(ccxt, EXCHANGE)({"enableRateLimit": True})
    ahora = pd.Timestamp.now(tz="UTC")
    inicio = ahora if modo == "simular" else ahora - pd.Timedelta(days=1095)
    parte = CAPITAL / len(SYMBOLS)
    while True:
        ev = eventos()
        if modo == "simular" and not any(e > ahora for e in ev):
            print("AVISO: eventos.csv no tiene noticias futuras; rellenalo.")
        for s in SYMBOLS:
            try:
                d = descargar(ex, s, inicio - pd.Timedelta(days=90))
                final, ops = simular(d, parte, ev, inicio)
            except Exception as err:
                print(s, "error:", err); continue
            print(f"\n{s}: {parte:.0f} -> {final:.0f} | operaciones: {len(ops)}")
            if modo == "backtest":
                p = d[d.t >= inicio]
                print(f"  Comprar y mantener: {parte * p.c.iloc[-1] / p.o.iloc[0]:.0f}")
            for t, lado, precio in ops[-5:]:
                print(f"  {t:%Y-%m-%d %H:%M} UTC {lado} {precio:.2f}")
        if modo != "simular": break
        time.sleep(900)
        ahora = pd.Timestamp.now(tz="UTC")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "backtest")
