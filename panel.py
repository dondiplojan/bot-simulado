"""Genera web/index.html con datos reales y dinero ficticio."""
import json, os, urllib.request
import pandas as pd
import bot

HISTORIA = pd.Timestamp("2026-07-01", tz="UTC")   # desde aqui: datos pasados
VIVO = pd.Timestamp("2026-12-24", tz="UTC")       # desde aqui: datos nuevos
URL = "https://data-api.binance.vision/api/v3/klines?symbol={}&interval=4h&startTime={}&limit=1000"

class Binance:   # solo datos publicos, sin claves
    def fetch_ohlcv(self, sym, tf, since, limit):
        with urllib.request.urlopen(URL.format(sym.replace("/", ""), since), timeout=30) as r:
            return [[x[0], *map(float, x[1:6])] for x in json.load(r)]

def grafico(series, marcas=()):
    todo = pd.concat([s for s, _, _ in series])
    lo, hi = todo.min(), todo.max()
    hi = hi if hi > lo else lo + 1
    t0, t1 = series[0][0].index[0], series[0][0].index[-1]
    seg = max((t1 - t0).total_seconds(), 1)
    x = lambda t: 70 + 720 * (t - t0).total_seconds() / seg
    y = lambda v: 230 - 210 * (v - lo) / (hi - lo)
    g = '<svg viewBox="0 0 800 260">'
    for v in (lo, (lo + hi) / 2, hi):
        g += f'<line x1="70" x2="790" y1="{y(v)}" y2="{y(v)}" stroke="#333"/><text x="0" y="{y(v)+4}">{v:,.0f}</text>'
    for s, color, _ in series:
        pts = " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in s.items())
        g += f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.5"/>'
    for t, lado, p in marcas:
        if t in series[0][0].index:
            c = "#2ecc71" if lado == "COMPRA" else "#ff5c5c"
            g += f'<circle cx="{x(t):.1f}" cy="{y(p):.1f}" r="4" fill="{c}"><title>{lado} {p:,.2f}</title></circle>'
    g += f'<text x="70" y="255">{t0:%d/%m/%Y}</text><text x="715" y="255">{t1:%d/%m/%Y}</text></svg>'
    return g + "".join(f'<b style="color:{c}">&#9632; {n}</b> ' for _, c, n in series)

def seccion(sym, d, ev):
    parte = bot.CAPITAL / len(bot.SYMBOLS)
    curva, est = [], {}
    final, ops = bot.simular(d, parte, ev, HISTORIA, curva, est)
    eq = pd.Series(dict(curva))
    p = d[d.t >= HISTORIA].set_index("t")
    hold = parte * p.c / p.o.iloc[0]
    caida = (eq / eq.cummax() - 1).min()
    nuevo, ops_vivo = bot.simular(d, parte, ev, VIVO) if d.t.iloc[-1] >= VIVO else (parte, [])
    ahora = (f"COMPRADO. Venderá si el precio baja a {est['stop']:,.2f}" if est["dentro"]
             else "FUERA, esperando una señal de compra")
    filas = "".join(f"<tr><td>{t:%d/%m %H:%M}</td><td>{l}</td><td>{v:,.2f}</td></tr>" for t, l, v in ops[::-1][:10])
    return f"""<section><h2>{sym}: {est['precio']:,.2f}</h2><p><b>{ahora}</b></p>
<p>Datos nuevos desde {VIVO:%d/%m/%Y}: {parte:,.0f} &rarr; {nuevo:,.0f} ({len(ops_vivo)} operaciones)</p>
<h3>Precio (verde compra, rojo venta)</h3>{grafico([(p.c, "#58a6ff", "Precio")], ops)}
<h3>Dinero ficticio desde {HISTORIA:%d/%m/%Y}: {final:,.0f} (peor caída {caida:.1%})</h3>
{grafico([(eq, "#f1c40f", "Bot"), (hold, "#999999", "Comprar y mantener")])}
<h3>Últimas operaciones (UTC)</h3><table>{filas}</table></section>"""

def pagina(datos, ev):
    cuerpo = "".join(seccion(s, d, ev) for s, d in datos.items())
    return f"""<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Mi bot simulado</title>
<style>body{{background:#0d1117;color:#eee;font-family:sans-serif;max-width:850px;margin:auto;padding:12px}}
section{{background:#161b22;border-radius:10px;padding:14px;margin:14px 0}}svg{{width:100%}}
text{{fill:#aaa;font-size:12px}}td{{padding:3px 12px}}</style>
<h1>Mi bot (dinero ficticio)</h1><p>Actualizado: {pd.Timestamp.now(tz="UTC"):%d/%m/%Y %H:%M} UTC.
Lo anterior al {VIVO:%d/%m} es una prueba con datos pasados.</p>{cuerpo}"""

if __name__ == "__main__":
    ex, ev = Binance(), bot.eventos()
    datos = {s: bot.descargar(ex, s, HISTORIA - pd.Timedelta(days=90)) for s in bot.SYMBOLS}
    os.makedirs("web", exist_ok=True)
    open("web/index.html", "w", encoding="utf-8").write(pagina(datos, ev))
