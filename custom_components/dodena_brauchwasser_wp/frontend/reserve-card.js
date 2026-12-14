/** Read-only hot-water availability card. No estimate is substituted for missing data. */
import { element, entityState, numberState, displayNumber, tr, shell, localPath, usableState } from './shared.js?v=0.1.19';

export function renderReserve(hass, instance, config) {
  const {card, body} = shell(hass, instance, 'warmwasservorrat', config);
  const get = key => entityState(hass, instance, 'sensor', `warmwasservorrat_${key}`);
  const num = key => numberState(get(key));
  const fmt = (key, digits, unit) => displayNumber(hass, num(key), digits, unit);
  function metric(label, value) {
    const box = element('div', undefined, 'metric');
    box.append(element('div', label, 'muted'), element('div', value, 'value'));
    return box;
  }
  function bar(value, max) {
    const track = element('div', undefined, 'bar');
    const span = element('span'); span.style.width = `${Math.max(0, Math.min(100, 100*value/max))}%`;
    track.append(span); return track;
  }
  const status = get('status');
  const fill = num('fuellstand');
  const target = num('zieltemperatur');
  const grid = element('div', undefined, 'grid');
  grid.append(metric(tr(hass, 'Thermischer Füllstand', 'Thermal storage fill'), fmt('fuellstand', 0, '%')),
    metric(tr(hass, 'Geschätzte Duschdauer', 'Estimated shower duration'), fmt('duschdauer', 0, 'min')));
  body.append(grid);
  if (fill !== null) body.append(bar(fill,100));
  const targetLabel = target === null ? '' : ` · ${displayNumber(hass,target,1,'°C')}`;
  const targetRow = element('div', undefined, 'row');
  targetRow.append(element('span', tr(hass,'Mischwasser bei Duschtemperatur','Mixed water at shower temperature')+targetLabel),
    element('strong', num('zielmenge') === null ? '—' : `${tr(hass,'ca.','approx.')} ${fmt('zielmenge',0,'l')}`));
  body.append(targetRow);
  const lower = num('szenario_min'), upper = num('szenario_max');
  if (lower !== null && upper !== null) {
    const scenario = element('div', undefined, 'section');
    scenario.append(element('strong', tr(hass,'Wasserzähler · Modellszenarien','Water meter · model scenarios')),
      metric(tr(hass,'Alles Warmwasser / alles Kaltwasser','All hot / all cold'), `${displayNumber(hass,lower,0,'l')} – ${displayNumber(hass,upper,0,'l')}`),
      element('div',tr(hass,'Nur gemeldeter Gesamtverbrauch; jüngste Entnahmen können fehlen. Keine garantierten Grenzen.','Reported total consumption only; recent draws may be missing. Not guaranteed bounds.'),'muted'));
    body.append(scenario);
  }
  if (!config.compact) {
    const section = element('div', undefined, 'section');
    section.append(element('strong',tr(hass,'Verfügbares Mischwasser · geschätzt','Available mixed water · estimated')));
    const targets = [35,38,40,45,50,55];
    const max = Math.max(1,...targets.map(t=>num(String(t))??0));
    for (const t of targets) {
      const val=num(String(t)); const row=element('div',undefined,'row');
      row.append(element('span',`${t} °C`), element('strong',val===null?'—':`${tr(hass,'ca.','approx.')} ${displayNumber(hass,val,0,'l')}`));
      section.append(row); if(val!==null) section.append(bar(val,max));
    }
    body.append(section);
    if (!config.hide_details) {
      const details=element('div',undefined,'grid');
      details.append(metric(tr(hass,'Mittlere Speichertemperatur','Average storage temperature'),fmt('mitteltemperatur',1,'°C')),
        metric(tr(hass,'Thermischer Energieinhalt','Stored thermal energy'),fmt('energie',2,'kWh')));
      body.append(details);
      const zones=element('div',undefined,'row muted');
      for(const [key,label] of [['oben','L3'],['mitte','L1'],['unten','L2']]) zones.append(element('span',`${label}: ${fmt(key,1,'°C')}`));
      body.append(zones);
    }
  }
  const quality=element('div',undefined,'section');
  quality.append(element('strong',tr(hass,'Prognosequalität','Prediction quality')),
    element('div',usableState(status)?status.state:tr(hass,'Noch keine gültigen Prognosedaten','No valid prediction data yet'),fill===null?'warning':'muted'));
  if(fill===null) quality.append(element('div',tr(hass,'Keine belastbare Literangabe. Bei Bedarf aktuelle Display-/L1–L3-Werte kalibrieren.','No reliable volume estimate. Calibrate current display/L1–L3 readings if needed.'),'muted'));
  else quality.append(element('div',tr(hass,'Schätzung, keine garantierte Entnahmemenge.','Estimate, not a guaranteed draw-off volume.'),'muted'));
  const path=localPath(config.calibration_path);
  if(path){const link=element('a',tr(hass,'Zur Entnahmekalibrierung','Open draw-off calibration'));link.href=path;quality.append(link);}
  body.append(quality);
  return card;
}
