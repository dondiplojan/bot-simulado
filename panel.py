"""Genera web/index.html con datos reales y dinero ficticio."""
import json, os, urllib.request
import pandas as pd
import bot

HISTORIA = pd.Timestamp("2026-07-01", tz="UTC")   # desde aqui: datos pasados
VIVO = pd.Timestamp("2026-12-24", tz="UTC")       # desde aqui: datos nuevos
URL = "https://data-api.binance.vision/api/v3/klines?symbol={}&interval={}&startTime={}&limit=1000"

class Binance:   # solo datos publicos, sin claves
    def fetch_ohlcv(self, sym, tf, since, limit):
        with urllib.request.urlopen(URL.format(sym.replace("/", ""), tf, since), timeout=30) as r:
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

def hora(t):
    return t.tz_convert("Europe/Madrid").strftime("%d/%m %H:%M")

def parejas(ops, d, precio_actual):
    motivos = bot.indicadores(d).set_index("t").motivo.shift()
    lista = []
    for t, lado, p in ops:
        if lado == "COMPRA":
            lista.append(dict(tc=t, pc=p, tv=None, pv=precio_actual, motivo=motivos[t]))
        else:
            lista[-1].update(tv=t, pv=p)
    for n, x in enumerate(lista, 1):
        x["n"] = n
        x["r"] = x["pv"] * (1 - bot.COSTE) / (x["pc"] * (1 + bot.COSTE)) - 1
    return lista

def seccion(sym, d, ev):
    parte = bot.CAPITAL / len(bot.SYMBOLS)
    curva, est = [], {}
    final, ops = bot.simular(d, parte, ev, HISTORIA, curva, est)
    eq = pd.Series(dict(curva))
    p = d[d.t >= HISTORIA].set_index("t")
    hold = parte * p.c / p.o.iloc[0]
    caida = (eq / eq.cummax() - 1).min()
    nuevo = bot.simular(d, parte, ev, VIVO)[0] if d.t.iloc[-1] >= VIVO else parte
    lista = parejas(ops, d, est["precio"])
    cerradas = [x for x in lista if x["tv"] is not None]
    ganadas = sum(x["r"] > 0 for x in cerradas)
    ahora = (f"&#128994; TIENE {sym.split("/")[0]} COMPRADO. Venderá si baja a {est['stop']:,.2f}"
             if est["dentro"] else "&#9898; NO TIENE NADA. Esperando señal de compra")
    filas = ""
    for x in lista[::-1][:15]:
        venta = f"{hora(x['tv'])}<br>{x['pv']:,.2f}" if x["tv"] is not None else "Aún abierta"
        color = "#2ecc71" if x["r"] > 0 else "#ff5c5c"
        filas += (f"<tr><td>{x['n']}</td><td>{hora(x['tc'])}<br>{x['pc']:,.2f}</td><td>{x['motivo']}</td>"
                  f"<td>{venta}</td><td style='color:{color}'>{x['r']:+.2%}</td></tr>")
    reciente = p.c[p.index >= p.index[-1] - pd.Timedelta(days=14)]
    marcas = [(t, l, v) for t, l, v in ops if t >= reciente.index[0]]
    return f"""<section><h2>{sym}: {est['precio']:,.2f}</h2><p class="estado">{ahora}</p>
<p>Prueba nueva: {parte:,.0f} &rarr; <b>{nuevo:,.0f}</b></p>
<h3>Operaciones</h3><div style="overflow-x:auto"><table><tr><th>N.º</th><th>&#128994; Compró</th><th>Por qué</th>
<th>&#128308; Vendió</th><th>Resultado</th></tr>{filas}</table></div>
<h3>Últimos 14 días (punto verde compra, rojo venta)</h3>{grafico([(reciente, "#58a6ff", "Precio")], marcas)}
<h3>Desde {HISTORIA:%d/%m/%Y}: {parte:,.0f} &rarr; {final:,.0f}</h3>
<p>Peor caída {caida:.1%}. Ganó {ganadas} de {len(cerradas)} operaciones cerradas.</p>
{grafico([(eq, "#f1c40f", "Bot"), (hold, "#999999", "Comprar y mantener")])}</section>"""

def comparar(ex, ev):
    parte = bot.CAPITAL / len(bot.SYMBOLS)
    datos = [bot.descargar(ex, s, HISTORIA - pd.Timedelta(days=90)) for s in bot.SYMBOLS]
    filas, usada = "", bot.ESTRATEGIA
    for nombre in ("Actual", "MACD", "Bollinger", "Volumen"):
        bot.ESTRATEGIA, total, caidas, res = nombre, 0, [], []
        for d in datos:
            curva = []
            final, ops = bot.simular(d, parte, ev, HISTORIA, curva)
            total += final
            eq = pd.Series(dict(curva))
            caidas.append((eq / eq.cummax() - 1).min())
            res += [v[2] * (1 - bot.COSTE) > c[2] * (1 + bot.COSTE) for c, v in zip(ops[::2], ops[1::2])]
        acierto = f"{sum(res) / len(res):.0%}" if res else "-"
        filas += f"<tr><td>{nombre}</td><td>{len(res)}</td><td>{acierto}</td><td>{min(caidas):.1%}</td><td>{total:,.0f}</td></tr>"
    bot.ESTRATEGIA = usada
    return f"""<section><h2>Comparación de estrategias</h2><p>Datos pasados desde {HISTORIA:%d/%m/%Y},
empezando con {bot.CAPITAL:,}. El bot usa: <b>{usada}</b>.</p><div style="overflow-x:auto"><table>
<tr><th>Estrategia</th><th>Cerradas</th><th>Aciertos</th><th>Peor caída</th><th>Dinero final</th></tr>{filas}</table></div></section>"""

def pagina(datos, ev, extra=""):
    cuerpo = "".join(seccion(s, d, ev) for s, d in datos.items())
    return f"""<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Mi bot simulado</title>
<style>body{{background:#0d1117;color:#eee;font-family:sans-serif;max-width:850px;margin:auto;padding:12px}}
section{{background:#161b22;border-radius:10px;padding:14px;margin:14px 0}}svg{{width:100%}}
text{{fill:#aaa;font-size:12px}}td,th{{padding:5px 8px;border-bottom:1px solid #333;text-align:left}}
.estado{{font-size:1.2em;font-weight:bold}}</style>
<h1>Mi bot (dinero ficticio)</h1><p>Actualizado: {hora(pd.Timestamp.now(tz="UTC"))} (hora peninsular).
Revisa el mercado cada hora aproximadamente y solo actúa si hay señal.
Las operaciones anteriores al {VIVO:%d/%m/%Y} son una prueba con datos pasados.</p>{cuerpo}{extra}"""

if __name__ == "__main__":
    ex, ev = Binance(), bot.eventos()
    datos = {s: bot.descargar(ex, s, HISTORIA - pd.Timedelta(days=90)) for s in bot.SYMBOLS}
    os.makedirs("web", exist_ok=True)
    open("web/index.html", "w", encoding="utf-8").write(pagina(datos, ev, comparar(ex, ev)))
