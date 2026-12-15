/** Shared, local-only dashboard discovery and native-card helpers. */
export const VERSION = '0.1.20';
export const ICON = '/dodena_hot_water_heat_pump-icon.png';
export const CARD_NAMES = {
  uebersicht: ['Warmwasserübersicht', 'Hot water overview'],
  warmwasservorrat: ['Warmwasservorrat', 'Hot water availability'],
  modus: ['Betriebsmodus', 'Operating mode'],
  temperatur: ['Temperatur kompakt', 'Temperature'],
  energie: ['Energie', 'Energy'],
  betriebsstatistik: ['Betriebsstatistik', 'Operating statistics'],
  kalibrierung: ['Kalibrierung', 'Calibration'],
  entnahmekalibrierung: ['Entnahmekalibrierung', 'Draw-off calibration'],
  vorrat_einstellungen: ['Vorratsmodell-Einstellungen', 'Storage model settings'],
  modellqualitaet: ['Modellqualität', 'Model quality'],
  kennlinien: ['Kennlinien', 'Performance curves'],
  langzeit: ['Langzeitauswertung', 'Long-term analysis'],
  referenzvergleich: ['Referenzvergleich', 'Reference comparison'],
  wartung: ['Wartung', 'Maintenance'],
};
const cache = new WeakMap();
const TTL = 30000;
export const german = hass => (hass?.locale?.language || hass?.language || navigator.language || 'de').toLowerCase().startsWith('de');
export const tr = (hass, de, en) => german(hass) ? de : en;
export const cardName = (hass, kind) => CARD_NAMES[kind]?.[german(hass) ? 0 : 1] || kind;
export const entityId = (instance, domain, key) => instance?.ids?.[`${domain}:${key}`];
export const entityState = (hass, instance, domain, key) => hass?.states?.[entityId(instance, domain, key)];
export const usableState = state => !!state && !['unknown', 'unavailable'].includes(state.state);
export function numberState(state) {
  if (!usableState(state) || state.state === '') return null;
  const value = Number(state.state);
  return Number.isFinite(value) ? value : null;
}
export function displayNumber(hass, value, digits = 0, unit = '') {
  return value === null || !Number.isFinite(value) ? '—' : new Intl.NumberFormat(german(hass) ? 'de-DE' : 'en', {
    maximumFractionDigits: digits,
  }).format(value) + (unit ? ` ${unit}` : '');
}
export function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}
export function localPath(value) {
  if (typeof value !== 'string' || !value.startsWith('/') || value.startsWith('//') || /[\\\x00-\x20]/.test(value)) return null;
  try {
    const path = new URL(value, window.location.origin);
    if (path.origin === window.location.origin) return path.pathname + path.search + path.hash;
  } catch (_) { /* Invalid navigation path; never use it. */ }
  return null;
}

export async function discover(hass) {
  const connection = hass?.connection;
  if (!connection || typeof hass.callWS !== 'function') throw new Error('Home Assistant connection unavailable');
  let item = cache.get(connection);
  const now = Date.now();
  if (!item) { item = {}; cache.set(connection, item); }
  if (item.pending) return item.pending;
  if (now - (item.at || 0) < TTL) {
    if (item.error) throw item.error;
    if (item.value) return item.value;
  }
  item.pending = Promise.resolve().then(() => hass.callWS({type: 'dodena_brauchwasser_wp/dashboard_cards'})).then(result => {
    if (!Array.isArray(result?.instances) || result.version !== VERSION) throw new Error('DODENA resource version mismatch; reload the app');
    item.value = result.instances;
    item.error = null;
    return item.value;
  }).catch(error => { item.error = error; item.value = null; throw error; }).finally(() => {
    item.at = Date.now(); item.pending = null;
  });
  return item.pending;
}

export function eligibleInstances(instances, kind) {
  return instances.filter(instance => !!instance.cards?.[kind]);
}
export function selectInstance(instances, kind, entryId) {
  const available = eligibleInstances(instances, kind);
  if (entryId) return available.find(instance => instance.entry_id === entryId) || null;
  return available.length === 1 ? available[0] : null;
}

// Translate card labels by stable domain/key. Existing backend state strings
// and chart legends are not translated in the browser or treated as data keys.
const EN = {
  operation_mode:'Operating mode · virtual', setting_target:'Target · model',
  temperatur_geschaetzt:'Estimated water temperature', temperatur_unsicherheit:'Estimated error ± K',
  temperatur_unsicherheit_status:'Estimate quality', zieltemperatur_effektiv:'Effective target',
  restheizdauer:'Estimated heating time remaining', prognose_status:'Forecast', betriebszustand:'Operating state',
  leistung:'Power', raumtemperatur:'Ambient temperature', manual_no_draw:'No hot water drawn since last measurement',
  push_heating:'Heating requests', push_cooling:'Cooling requests', calibration_interval_heating:'Heating interval',
  calibration_interval_cooling:'Cooling interval', messanfrage:'Request measurement', extended_save:'Save calibration',
  extended_clear:'Discard input', confirm_last_no_draw:'Confirm last measurement as draw-free',
  kalibrierung_lernstatus:'Latest calibration · learning status', modell_temperaturabdeckung:'Temperature coverage',
  modell_status:'Model status', modell_mae:'Validation error', vorhersage_mae:'Observed prediction error',
  modellvergleich_status:'Experimental model comparison', temperaturschichtung_status:'Thermal stratification',
  validierung_wp:'Heat pump', validierung_abkuehlung:'Cooling', validierung_heizstab:'Heater', validierung_kombi:'Combined heating',
  manual_temperature:'Water temperature', messung_speichern:'Save manual measurement',
  verbrauch_tag:'Today', verbrauch_woche:'This week', verbrauch_monat:'This month', verbrauch_jahr:'This year',
  waermepumpe_laufzeit_tag:'Heat pump today', heizstab_laufzeit_tag:'Heater today', heizung_laufzeit_tag:'Heating today',
  kompressorstarts_tag:'Compressor starts today', kompressorpause_dauer_tag:'Compressor pauses today', betriebszyklus_status:'Cycle continuity',
  warmwasservorrat_status:'Prediction quality', warmwasservorrat_mitteltemperatur:'Average storage temperature · estimated',
  warmwasservorrat_energie:'Stored thermal energy · estimated', warmwasservorrat_fuellstand:'Thermal storage fill · estimated',
  warmwasservorrat_zieltemperatur:'Shower temperature', warmwasservorrat_zielmenge:'Mixed water at shower temperature · estimated',
  warmwasservorrat_duschdauer:'Shower duration · estimated', warmwasservorrat_oben:'Effective L3 zone',
  warmwasservorrat_mitte:'Effective L1 zone', warmwasservorrat_unten:'Effective L2 zone',
  reserve_setting_cold:'Cold water inlet', reserve_setting_flow:'Shower flow', reserve_setting_target:'Shower temperature',
  reserve_setting_lead:'Cold preflow · assumption', reserve_setting_bucket:'Volume per bucket',
  reserve_setting_zone_top:'L3 weight', reserve_setting_zone_middle:'L1 weight', reserve_setting_zone_bottom:'L2 weight',
  entnahme_status:'Draw-off session status', entnahme_liter:'Drawn volume', entnahme_schritte:'Saved steps',
  entnahme_modell_status:'Model status', entnahme_letzte_menge:'Last completed session · total volume',
  entnahme_letzte_warmmenge:'Last session · bucket means ≥ target − 1 K', entnahme_oberzone_status:'Outlet zone investigation',
  entnahme_durchfluss_gemessen:'Measured flow', entnahme_durchfluss_vorschlag:'Suggested flow setting',
  entnahme_kaltvorlauf_gelernt:'Learned cold preflow', entnahme_lieferfaktor:'Effective delivery factor',
  warmwasservorrat_szenario_cold_learning:'Scenario with estimated cold-water use',
  cold_water_status:'Cold-water learning status', learn_wc_flush:'Learn WC flush',
  draw_use_flow:'Apply measured flow', draw_start:'Start session / save initial readings', draw_begin:'Begin bucket fill',
  draw_end:'End bucket fill', draw_save:'Save bucket', draw_correct:'Correct last step', draw_clear:'Discard input',
  draw_finish:'Complete session', draw_abort:'Abort session', draw_input_liters:'Actual liters', draw_input_bucket_temp:'Mixed bucket temperature',
  longterm_range:'Time range', telemetry_enabled:'Record operating data', telemetry_log_minutes:'Interval', telemetry_log_days:'Retention',
  datenaufzeichnung_status:'Recording status', csv_export:'Export CSV', referenzvergleich_status:'Model comparison',
  referenz_full_ref:'A · full references', referenz_reduced_ref:'B · reduced references', referenz_no_ref:'C · real measurements only',
};
const FIELD = {display:'Display temperature', L1:'L1 · T_HIGH', L2:'L2 · T_LOW', L3:'L3 · T_DOME', L4:'L4 · T_AIR', L5:'L5 · T_EVAP', bucket_temp:'Mixed bucket temperature', liters:'Actual liters'};
export function fieldLabel(hass, key) {
  if (german(hass)) return ({display:'Displaytemperatur', bucket_temp:'Eimertemperatur', liters:'Tatsächliche Liter'})[key] || FIELD[key] || key;
  return FIELD[key] || key;
}
export function translateNative(config, hass, instance, kind, title) {
  const reverse = Object.fromEntries(Object.entries(instance.ids).map(([key,id]) => [id, key.split(':').slice(1).join(':')]));
  function visit(card) {
    const clone = {...card};
    if (!german(hass)) {
      if (clone.title) clone.title = `${instance.name} · ${cardName(hass,kind)}`;
      if (clone.name && clone.entity) clone.name = EN[reverse[clone.entity]] || clone.name;
    }
    if (clone.cards) clone.cards = clone.cards.map(visit);
    if (clone.card) clone.card = visit(clone.card);
    if (clone.entities) clone.entities = clone.entities.map(row => {
      if (german(hass)) return {...row};
      if (row.type === 'section') return {...row, label:({Messanfragen:'Measurement requests','Manuelle Messung':'Manual measurement',Validierung:'Validation'})[row.label] || row.label};
      const key = reverse[row.entity] || '';
      const field = key.match(/^(?:draw_input_|calibration_number_)(.+)$/)?.[1];
      const target = key.match(/^warmwasservorrat_(\d+)$/)?.[1];
      return {...row, name:EN[key] || (field ? fieldLabel(hass,field) : target ? `Mixed water at ${target} °C · estimated` : row.name)};
    });
    return clone;
  }
  const result = visit(config);
  if (title) {
    if (result.type === 'vertical-stack') {
      const child = result.cards.find(c => c.title);
      if (child) child.title = title;
    } else result.title = title;
  }
  return result;
}

export async function nativeCard(config, hass) {
  const helper = await window.loadCardHelpers?.();
  if (!helper?.createCardElement) throw new Error('Native card helper unavailable');
  const card = helper.createCardElement(config);
  card.hass = hass;
  return card;
}

export const STYLE = `
  :host{display:block;color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,inherit)}
  ha-card{overflow:hidden} .body{padding:16px;display:grid;gap:12px} .head{display:flex;align-items:center;gap:10px;font-size:1.15rem;font-weight:600;overflow-wrap:anywhere}
  .head img{width:32px;height:32px;object-fit:contain;flex:none} .muted{color:var(--secondary-text-color);font-size:.87rem;line-height:1.4;overflow-wrap:anywhere}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,125px),1fr));gap:10px} .metric{display:grid;gap:4px;padding:10px;border:1px solid var(--divider-color);border-radius:8px;min-width:0}
  .value{font-size:1.35rem;font-weight:600;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}.row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-variant-numeric:tabular-nums;flex-wrap:wrap}
  .bar{height:9px;border-radius:10px;background:var(--divider-color);overflow:hidden}.bar>span{display:block;height:100%;background:var(--primary-color);border-radius:10px;transition:width .25s}
  .section{border-top:1px solid var(--divider-color);padding-top:12px;display:grid;gap:8px}.warning{color:var(--warning-color,var(--primary-text-color));font-size:.9rem;overflow-wrap:anywhere}
  .actions{display:flex;gap:8px;flex-wrap:wrap}.actions button{font:inherit;border:1px solid var(--divider-color);border-radius:8px;padding:9px 12px;color:var(--primary-text-color);background:var(--card-background-color);cursor:pointer;min-height:44px;text-align:left}
  .actions button.primary{background:var(--primary-color);color:var(--text-primary-color,#fff);border-color:transparent}.actions button:disabled{opacity:.45;cursor:default}.actions button:focus-visible,a:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
  a{color:var(--primary-color);font-weight:500;overflow-wrap:anywhere}.error{color:var(--error-color,var(--primary-text-color));font-size:.9rem;overflow-wrap:anywhere}.native{min-width:0}
`;
export function heading(hass, instance, kind, config) {
  const head = element('div', undefined, 'head');
  if (config.show_logo) { const image = element('img'); image.src = ICON; image.alt = 'DODENA'; head.append(image); }
  head.append(element('span', config.title || `${instance.name} · ${cardName(hass,kind)}`));
  return head;
}
export function shell(hass, instance, kind, config) {
  const card = element('ha-card'); const body = element('div', undefined, 'body');
  body.append(heading(hass,instance,kind,config)); card.append(body); return {card,body};
}
export function messageCard(message) {
  const card = element('ha-card'); const body = element('div', undefined, 'body');
  body.append(element('strong','DODENA'),element('div',message,'muted')); card.append(body); return card;
}
