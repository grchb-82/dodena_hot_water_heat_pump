"""Local SVG charts: no remote resources, libraries, or HTML in data."""
from html import escape
import math
from .model import predict, numeric, parse_time, valid
from .learning import provisional_details
from .source_calibration import project_combined
from .reference_quality import review, reference_key

W,H=800,500
L,R,T,B=72,775,86,405

class Chart:
    def __init__(self,title,xlabel,ylabel,xlo,xhi,ylo,yhi,height=500,x_digits=0,y_digits=0,x_formatter=None):
        self.xlo,self.xhi,self.ylo,self.yhi=xlo,xhi,ylo,yhi
        self.parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="{height}" viewBox="0 0 800 {height}">',f'<rect width="800" height="{height}" rx="12" fill="#ffffff"/>','<g font-family="Arial,sans-serif" fill="#172536">']
        self.text(24,30,title,22,weight='bold'); self.text((L+R)/2,449,xlabel,15,anchor='middle'); self.text(L,T-15,ylabel,14)
        for i in range(6):
            v=ylo+(yhi-ylo)*i/5; y=self.y(v); self.line(L,y,R,y,'#e1e6eb',1); self.text(L-9,y+5,f'{v:.{y_digits}f}',13,anchor='end')
            v=xlo+(xhi-xlo)*i/5; x=self.x(v); self.line(x,T,x,B,'#e1e6eb',1); self.text(x,B+22,x_formatter(v) if x_formatter else f'{v:.{x_digits}f}',11 if x_formatter else 13,anchor='middle')
        self.line(L,T,L,B,'#526575',1);self.line(L,B,R,B,'#526575',1)
    def x(self,v):return L+(v-self.xlo)/(self.xhi-self.xlo)*(R-L)
    def y(self,v):return B-(max(self.ylo,min(self.yhi,v))-self.ylo)/(self.yhi-self.ylo)*(B-T)
    def text(self,x,y,s,size=14,anchor='start',weight='normal',color='#172536'):
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{color}">{escape(str(s))}</text>')
    def line(self,x,y,xx,yy,color,width=2,dash=False):
        self.parts.append(f'<path d="M{x:.1f} {y:.1f} L{xx:.1f} {yy:.1f}" fill="none" stroke="{color}" stroke-width="{width}"'+(' stroke-dasharray="6 5"' if dash else '')+'/>')
    def point(self,x,y,color,r=4,outline=False,hollow=False):
        if self.xlo<=x<=self.xhi and self.ylo<=y<=self.yhi:
            self.parts.append(f'<circle cx="{self.x(x):.1f}" cy="{self.y(y):.1f}" r="{r}" fill="{"none" if hollow else color}"'+(f' stroke="{color if hollow else "#172536"}" stroke-width="2"' if outline or hollow else '')+'/>')
    def curve(self,fn,color,width=2,inside=None):
        prev=None
        for i in range(101):
            x=self.xlo+(self.xhi-self.xlo)*i/100; y=fn(x)
            if not math.isfinite(y):prev=None;continue
            if prev is not None:self.line(self.x(prev[0]),self.y(prev[1]),self.x(x),self.y(y),color,width,inside is not None and not (inside[0]<=x<=inside[1] and inside[0]<=prev[0]<=inside[1]))
            prev=x,y
    def finish(self):return ''.join(self.parts+['</g></svg>']).encode('utf-8')


def heating_chart(rows,refs,model,report,values,config,combined_model=None,fit_rows=None):
    active,early=provisional_details(rows if fit_rows is None else fit_rows,refs,config['target']) if not model else (model,[])
    report=report if model else early
    room=values.get('raumtemperatur')
    room=room if room is not None else active.get('room_ref',13)
    other=[r for r in report[:5] if r.get('model') and r.get('type')!=active.get('type')]
    powers=[r['power'] for r in rows if r.get('mode')=='Waermepumpe' and numeric(r.get('power')) is not None and config['pump_min']<=r['power']<=config['pump_max']]
    combined=project_combined(rows,config); powers.extend(r['power'] for r in combined)
    powers.extend(r['power'] for r in refs if numeric(r.get('power')) is not None and config['pump_min']<=r['power']<=config['pump_max'])
    if values.get('betriebszustand')=='Wärmepumpe' and numeric(values.get('leistung')) is not None:powers.append(values['leistung'])
    xlo,xhi=config['pump_min'],config['pump_max']
    if powers and max(powers)-min(powers)>=10:
        margin=max(15,(max(powers)-min(powers))*.2)
        xlo=max(xlo,10*math.floor((min(powers)-margin)/10));xhi=min(xhi,10*math.ceil((max(powers)+margin)/10))
    chart=Chart('DODENA · Leistungskennlinie','Elektrische Leistung (W)','Wassertemperatur (°C)',xlo,xhi,0,75,height=628 if other else 574)
    metric=numeric(active.get('mae'))
    if metric is None and not model:
        from statistics import mean
        points=[r for r in active.get('fit_point_weights',[]) if r.get('kind')=='manual']
        errors=[abs(predict(active,{'power':r['power'],'room':r.get('room')})-r['water']) for r in points if r.get('room') is not None]
        metric=mean(errors) if errors else None
    suffix=f" · {'Validierungs-MAE' if model else 'Fit-MAE'} {metric:.1f} K" if metric is not None else ' · Fehler nicht bestimmbar'
    chart.text(24,51,f"{active.get('type','Linear')} · {'validiert' if model and values.get('validierung_wp','Validiert')=='Validiert' else 'nicht validiert'} · Raum {room:.1f} °C"+suffix,12)
    colors=('#a4aeb8','#9b7ac5','#68a5ab','#b5a679','#a9b5c5')
    for i,rec in enumerate(other):
        m=rec.get('model')
        if m and m.get('type')!=active.get('type'):
            chart.curve(lambda p:max(5,min(75,predict(m,dict(power=p,room=room)))),colors[i],1.6,inside=(m['pmin'],m['pmax']))
    chart.curve(lambda p:max(5,min(config.get('wp_limit',75),predict(active,dict(power=p,room=room)))),'#286ba9',3,inside=(active['pmin'],active['pmax']))
    if active.get("kink") is not None:
        k=active["kink"]; chart.point(k,predict(active,dict(power=k,room=room)),"#286ba9",6,outline=True)
    weights={(r.get('time'),r['power'],r['water']):r['effective_weight'] for r in active.get('fit_point_weights',[]) if r.get('kind')=='manual'}
    for r in rows[-500:]:
        p,t=numeric(r.get('power')),numeric(r.get('water'))
        if r.get('mode')=='Waermepumpe' and p is not None and t is not None:
            w=weights.get((r.get('time'),p,t))
            chart.point(p,t,'#31835e' if valid(r) else '#a7b0b8',round(max(2.5,min(7.,4*math.sqrt(w if w is not None else 1.))),1),hollow=bool(active.get('fit_point_weights') is not None and w is None))
    if combined_model:chart.curve(lambda p:max(5,min(75,predict(combined_model,dict(power=p,room=room)))),'#8154a5',2,inside=(combined_model['pmin'],combined_model['pmax']))
    for r in combined[-500:]:chart.point(r['power'],r['water'],'#8154a5',5,hollow=True)
    flagged={reference_key(r) for r in review(refs)}
    for r in refs[-100:]:
        if r.get('power') is not None:
            if reference_key(r) in flagged:chart.point(r['power'],r['water'],'#9c5864',7,hollow=True)
            else:chart.point(r['power'],r['water'],'#d4902b',6 if r.get('weight',.2)>=1 else 4 if r.get('weight',.2)>=.5 else 3,True)
    if values.get('betriebszustand')=='Wärmepumpe' and values.get('leistung') is not None and values.get('temperatur_geschaetzt') is not None:
        chart.point(values['leistung'],values['temperatur_geschaetzt'],'#c44343',7,hollow=True)
    chart.text(24,473,'Blau: aktiv, gestrichelt: Extrapolation · Grün: geeignete Messungen · Grau: übrige Messungen',13)
    chart.text(24,490,'Orange: Referenzen (Größe = Gewicht) · Rot: Schätzung · Dünne Linien: Modellkandidaten',13)
    chart.text(24,507,'Violett: separate Kombimessungen (geschätzter WP-Anteil); Heizstab siehe thermische Kalibrierung',12)
    used=active.get('fit_reference_inputs')
    if used is not None:
        for r in used:chart.point(r['power'],r['water'],'#a36110',9,hollow=True)
        chart.text(24,524,f"Ring: Referenzgruppe im Fit · Eingangsgewicht gesamt {active['fit_reference_weight']:.2f} (vor robuster Gewichtung)",12)
    else:chart.text(24,524,'Älterer Fit: tatsächliches Referenz-Eingangsgewicht nicht dokumentiert',12)
    chart.text(24,542,'Messpunktgröße Grün/Grau: effektives Fit-Gewicht; hohl = nicht im Fit. Rohmessungen bei jeweiliger Raumtemperatur.',11)
    chart.text(24,557,'Bordeaux hohl: auffällige Referenzleistung · Details: Modelltyp / Diagnose.' if flagged else 'Details zu Einzelgewichten und Temperaturbereichsfehlern: Modelltyp / Diagnose.',11)
    for i,rec in enumerate(other):
        x=24+(i%2)*380; y=580+(i//2)*15
        chart.line(x,y-4,x+18,y-4,colors[i],2);chart.text(x+23,y,f"{rec['type']} ({'Fit' if rec.get('provisional') else 'MAE'} {rec['mae']:.1f} °C)",12)
    return chart.finish()


def cooling_chart(rows,loss,values,config):
    room=values.get('raumtemperatur'); room=room if room is not None else 13
    target=config['target']; u=loss.get('u',1.0); capacity=config['volume']*1.163
    threshold=numeric(values.get('einschalttemperatur')); threshold=threshold if threshold is not None else target-config['hysteresis']
    points=[r['water'] for r in rows if r.get('cooling_session') and numeric(r.get('water')) is not None]
    endpoint=room+(target-room)*math.exp(-u*24/capacity)
    low=max(0,5*math.floor(min([target,threshold,endpoint]+points)/5)-5); high=min(80,5*math.ceil(max([target,threshold,endpoint]+points)/5)+5)
    chart=Chart('DODENA · Abkühlkennlinie','Stunden seit Abkühlbeginn','Wassertemperatur (°C)',0,24,low,high)
    chart.text(24,51,f"{'Validiert' if loss.get('validated') else loss.get('status','Annahme')} · {u:.3f} W/K · Raum {room:.1f} °C",14)
    chart.curve(lambda h:room+(target-room)*math.exp(-u*h/capacity),'#286ba9',3)
    starts={}
    for r in rows:
        session=r.get('cooling_session'); t=numeric(r.get('water'))
        if not session or t is None:continue
        ts=parse_time(r['time']); starts.setdefault(session,ts)
        try: start=float(session)
        except (ValueError,TypeError):start=starts[session]
        chart.point((ts-start)/3600,t,'#31835e' if r.get('no_draw') else '#a7b0b8',4)
    threshold=numeric(values.get('einschalttemperatur')); threshold=threshold if threshold is not None else target-config['hysteresis']; y=chart.y(threshold)
    chart.line(L,y,R,y,'#d4902b',2,True)
    chart.text(24,473,'Blau: Modell ab Sollwert ohne Entnahme · Grün: Messung ohne Entnahme bestätigt',13)
    chart.text(24,490,'Grau: andere Abkühlmessungen · Orange: vermutete Einschalttemperatur',13)
    return chart.finish()


def heater_chart(rows,cop_model,config):
    pairs=[]
    for a,b in zip(rows,rows[1:]):
        if a.get('mode')!=b.get('mode') or b.get('mode')!='Heizstab' or not b.get('heat_no_draw') or not b.get('heat_interval_valid'):continue
        he=numeric(b.get('interval_heater_wh')); loss=numeric(b.get('interval_loss_wh'))
        if he is not None and loss is not None and he>0:pairs.append((he,b['water']-a['water'],loss))
    xmax=max(500.,max((v[0] for v in pairs),default=0.)*1.1); capacity=config['volume']*1.163; factor=cop_model.get('heater_factor') or 1.
    ymax=max(5.,xmax*factor/capacity,max((v[1] for v in pairs),default=0.))*1.15
    chart=Chart('DODENA · Heizstabkalibrierung','Elektrische Heizstabenergie (Wh)','Temperaturanstieg (K)',0,xmax,min(0.,min((v[1] for v in pairs),default=0.)),ymax)
    chart.text(24,51,f"{'Vorläufig gelernt' if cop_model.get('heater_factor') else 'Thermische Annahme'} · Faktor {factor:.2f} · {len(pairs)} Messintervalle",14)
    chart.curve(lambda x:x*factor/capacity,'#286ba9',3)
    for e,t,loss in pairs:chart.point(e,t+loss/capacity,'#d4902b',5)
    chart.text(24,473,'Blau: Energie / Wärmekapazität · Orange: gemessener Anstieg plus geschätzte Verluste',13)
    chart.text(24,490,'Nur zusammenhängende Heizstabintervalle mit bestätigter fehlender Entnahme.',13)
    return chart.finish()
