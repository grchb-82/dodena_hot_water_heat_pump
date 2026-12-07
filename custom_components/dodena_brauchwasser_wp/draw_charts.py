"""Measured bucket-average temperatures and post-draw probe observations."""
from .charts import Chart
from .draw_analysis import latest_finished, outlet_evidence, measured_flow
from .model import numeric

COLORS = {'display': '#286ba9', 'L1': '#c15a34', 'L2': '#31835e', 'L3': '#8154a5'}


def chart(data):
    series = data.get('active') or latest_finished(data)
    steps = (series or {}).get('steps', [])
    total = sum(numeric(s.get('liters')) or 0. for s in steps)
    cfg = (series or {}).get('config', {})
    target, cold = numeric(cfg.get('target')), numeric(cfg.get('cold'))
    temperatures = [v for s in [((series or {}).get('initial', {})), *steps]
                    for raw in [s.get('bucket_temp'), *(s.get('fields', {}).get(k) for k in COLORS)]
                    if (v := numeric(raw)) is not None]
    ymax = max(60., max(temperatures, default=55.)+3)
    c = Chart('DODENA · Entnahmekennlinie', 'Kumulierte Mischwasserentnahme (l)',
              'Temperatur (°C)', 0, max(10., total), 0, ymax, height=610)
    if not series:
        c.text(24, 52, 'Noch keine Entnahmemessreihe gespeichert.', 13)
        return c.finish()
    c.text(24, 52, f"{len(steps)} Eimer · {total:.1f} l · " +
           ('laufende Messreihe' if series.get('status') == 'active' else 'letzte abgeschlossene Messreihe'), 13)
    if target is not None:
        c.line(c.x(0), c.y(target), c.x(max(10., total)), c.y(target), '#949ba3', 1.5, True)
    if cold is not None:
        c.line(c.x(0), c.y(cold), c.x(max(10., total)), c.y(cold), '#6894b1', 1, True)
    for k, color in COLORS.items():
        value = numeric(series.get('initial', {}).get('fields', {}).get(k))
        if value is not None:
            c.point(0, value, color, 4, hollow=not series.get('initial', {}).get('coherent'))
    position = 0.
    for s in steps:
        amount = numeric(s.get('liters'))
        if amount is None or amount <= 0:
            continue
        end = position+amount
        bucket = numeric(s.get('bucket_temp'))
        if bucket is not None:
            c.line(c.x(position), c.y(bucket), c.x(end), c.y(bucket), '#242b32', 3,
                   not s.get('draw_valid') or bool(s.get('gap')))
            c.point((position+end)/2, bucket, '#242b32', 3, hollow=not s.get('draw_valid'))
        for k, color in COLORS.items():
            value = numeric(s.get('fields', {}).get(k))
            if value is not None:
                c.point(end, value, color, 4, hollow=not s.get('coherent') or bool(s.get('corrected')))
        position = end
    for i, (k, color) in enumerate(COLORS.items()):
        c.text(24+i*175, 480, k, 14, color=color)
    c.text(24, 502, 'Schwarz: gemessene Eimermittel über das jeweilige Volumen; farbig: Fühler nach Entnahme.', 12)
    c.text(24, 523, 'Keine zeitgleiche Auslauftemperatur; offene Punkte / gestrichelte Eimer: eingeschränkte Qualität.', 12)
    flow = measured_flow(series)
    if flow['flow'] is not None:
        c.text(24, 544, f"Durchfluss {flow['flow']:.2f} l/min · {flow['included']} gültige Zeiten, {flow['excluded']} ausgeschlossen", 13)
    evidence = outlet_evidence(series)
    c.text(24, 565, f"Eimermittel > Fühlermaximum nach Entnahme +1 K: {len(evidence['post_draw_discrepancies'])} Schritte", 12)
    c.text(24, 586, 'Virtuelle Auslaufzone: Untersuchung, keine veränderte produktive Prognose.', 12)
    return c.finish()
