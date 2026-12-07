/** Guided state-machine UI. Only explicit user actions call native HA buttons. */
import { element, entityId, entityState, numberState, displayNumber, usableState, fieldLabel, tr, shell, nativeCard, translateNative } from './shared.js?v=0.1.18';
const PHASE_ACTIONS={idle:['start','clear'],ready:['begin','correct','finish','abort'],drawing:['end','abort'],interrupted_draw:['end','abort'],awaiting_values:['save','clear','abort'],correction:['save','clear','abort']};
const ACTIONS={
  start:['Messreihe starten','Start measurement session'],begin:['Eimerfüllung beginnen','Begin bucket fill'],end:['Eimerfüllung beendet','End bucket fill'],
  save:['Messschritt speichern','Save measurement'],clear:['Eingaben verwerfen','Discard input'],correct:['Letzten Messschritt korrigieren','Correct last measurement'],
  finish:['Messreihe abschließen','Complete session'],abort:['Messreihe abbrechen','Abort session']
};
const INSTRUCTIONS={
  idle:['Ausgangstemperaturen am Speicher eingeben. Kein Warmwasser vorlaufen lassen.','Enter initial storage temperatures. Do not run hot water before the test.'],
  ready:['Eimerfüllung beginnen drücken, danach Wasser aufdrehen. Oder Messreihe abschließen.','Press begin bucket fill, then open the tap. Or complete the session.'],
  drawing:['Eimer füllen. Wasser abstellen und sofort Eimerfüllung beendet drücken.','Fill the bucket. Close the tap and immediately press end bucket fill.'],
  interrupted_draw:['Nach Neustart: Wasser abstellen, Entnahme beenden oder Messreihe abbrechen. Beobachtungslücke.','After restart: close the tap and end or abort the draw. Observation gap.'],
  awaiting_values:['Wasser im Eimer durchmischen, Temperatur und tatsächliche Liter eingeben. Danach Fühler ablesen und speichern.','Mix the bucket water, enter its temperature and actual volume, then enter probes and save.'],
  correction:['Nur die ursprünglich abgelesenen Werte korrigieren; ursprüngliche Literzahl beibehalten.','Correct only the original readings; retain the original bucket volume.']
};
const QUALITY={observation_gap:['Beobachtungslücke: Messreihe für Modelllernen eingeschränkt.','Observation gap: model learning is restricted.'],invalid_energy:['Energiebilanz unvollständig; Messreihe für Modelllernen eingeschränkt.','Incomplete energy balance; model learning is restricted.'],invalid_step:['Mindestens ein Messschritt ist nicht lerngeeignet.','At least one step is not suitable for learning.'],deadline_passed:['Zeitgrenze überschritten; Messung ggf. nicht zum Lernen geeignet.','Time limit exceeded; measurement may not be suitable for learning.']};

export class DrawGuide {
  constructor(hass,instance,config) {
    this.hass=hass;this.instance=instance;this.config=config;this.token=0;this.closed=false;
    const {card,body}=shell(hass,instance,'entnahmekalibrierung',config);this.element=card;
    this.status=element('strong');this.instructions=element('div',undefined,'muted');this.total=element('div',undefined,'value');
    this.countdown=element('div',undefined,'muted');this.missing=element('div',undefined,'warning');
    this.fields=element('div',undefined,'native');this.actions=element('div',undefined,'actions');this.quality=element('div',undefined,'warning');
    this.error=element('div',undefined,'error');this.last=element('div',undefined,'section');this.chart=element('div',undefined,'native');
    body.append(this.status,this.instructions,this.total,this.countdown,this.missing,this.fields,this.actions,this.error,this.quality,this.last,this.chart);
    this.timer=setInterval(()=>this.tick(),1000);
    this.update(hass);
  }
  destroy(){this.closed=true;this.token++;clearInterval(this.timer);}
  currentState(){return entityState(this.hass,this.instance,'sensor','entnahme_status');}
  update(hass){
    if(this.closed)return;
    this.hass=hass;
    const status=this.currentState();const guide=usableState(status)?status.attributes?.ablauf:null;
    if(guide?.server_time!==this.guide?.server_time)this.received=performance.now();
    this.guide=guide;
    const phase=guide?.phase;
    this.status.textContent=usableState(status)?status.state:tr(hass,'Status nicht verfügbar','Status unavailable');
    this.instructions.textContent=phase?tr(hass,...(INSTRUCTIONS[phase]||['Status prüfen','Check state'])):'';
    this.total.textContent=guide?`${displayNumber(hass,guide.liters,1,'l')} · ${guide.steps} ${tr(hass,'Messschritte','steps')}`:'—';
    this.syncNative(phase);
    this.renderSummary(status?.attributes?.letzte_messreihe);
    this.renderActions(phase);
    this.tick();
  }
  syncNative(phase){
    // Native number inputs are recreated only when the phase or entity map
    // changes; regular HA updates never reset an in-progress edit.
    const definition=this.instance.cards.entnahmekalibrierung;
    const rows=(definition.type==='entities'?definition:definition.cards?.find(c=>c.type==='entities'))?.entities||[];
    const translated=translateNative({type:'entities',entities:rows,show_header_toggle:false},this.hass,this.instance,'entnahmekalibrierung');
    const keys=phase==='idle' ? ['reserve_setting_target','reserve_setting_bucket','reserve_setting_cold','draw_input_display','draw_input_L1','draw_input_L2','draw_input_L3','draw_input_L4','draw_input_L5'] : ['awaiting_values','correction'].includes(phase) ? ['draw_input_liters','draw_input_bucket_temp','draw_input_display','draw_input_L1','draw_input_L2','draw_input_L3','draw_input_L4','draw_input_L5'] : [];
    const ids=keys.map(k=>entityId(this.instance,'number',k));
    const fields=ids.map(id=>translated.entities.find(r=>r.entity===id)).filter(Boolean);
    // A correction must reconfirm the original volume if the draft expires.
    // The backend rejects any attempt to change the physical volume.
    const fieldConfig={type:'entities',show_header_toggle:false,entities:fields};
    const chartConfig=definition.cards?.find(c=>c.type==='picture-entity');
    this.loadNative('fieldNative',this.fields,fields.length?fieldConfig:null);
    this.loadNative('chartNative',this.chart,this.config.compact?null:chartConfig);
  }
  async loadNative(key,host,config){
    const signature=JSON.stringify(config||null);
    if(this[key+'Signature']===signature){if(this[key])this[key].hass=this.hass;return;}
    this[key+'Signature']=signature;this[key]=null;host.replaceChildren();if(!config)return;
    try {
      const child=await nativeCard(config,this.hass);
      if(this.closed||this[key+'Signature']!==signature)return;
      this[key]=child;child.hass=this.hass;host.replaceChildren(child);
    } catch (_) {
      if(!this.closed&&this[key+'Signature']===signature)host.replaceChildren(element('div',tr(this.hass,'Native Anzeige nicht verfügbar. YAML-Karte verwenden.','Native display unavailable. Use the YAML card.'),'error'));
    }
  }
  renderSummary(summary){
    const signature=JSON.stringify([summary,this.hass?.locale?.language,this.config.hide_details]);
    if(signature===this.summarySignature)return;this.summarySignature=signature;this.last.replaceChildren();
    if(!summary?.steps||this.config.hide_details){this.last.hidden=true;return;}
    this.last.hidden=false;this.last.append(element('strong',tr(this.hass,'Letzte abgeschlossene Messreihe','Last completed session')));
    const lines=[
      [tr(this.hass,'Gesamtmenge','Total volume'),displayNumber(this.hass,summary.liters,1,'l')],
      [tr(this.hass,'Eimer ≥ Soll −1 K','Bucket means ≥ target −1 K'),displayNumber(this.hass,summary.qualified_liters,1,'l')],
      [tr(this.hass,'Zum Lernen geeignet','Suitable for learning'),summary.suitable?tr(this.hass,'Ja','Yes'):tr(this.hass,'Nein','No')],
      [tr(this.hass,'Gemessener Durchfluss','Measured flow'),displayNumber(this.hass,summary.flow?.flow??null,2,'l/min')],
      [tr(this.hass,'Gelernter Kaltvorlauf','Learned cold preflow'),displayNumber(this.hass,summary.lead??null,1,'l')]
    ];
    for(const [label,value] of lines){const row=element('div',undefined,'row');row.append(element('span',label),element('strong',value));this.last.append(row);}
    if(summary.outlet?.bracket_discrepancies?.length)this.last.append(element('div',tr(this.hass,'Zeitversetzte Messungen sprechen für die Untersuchung einer virtuellen Auslaufzone.','Time-offset readings motivate investigation of a virtual outlet zone.'),'muted'));
  }
  renderActions(phase){
    const signature=JSON.stringify([phase,this.hass?.locale?.language,this.instance.ids]);
    if(signature===this.actionSignature)return;this.actionSignature=signature;this.actions.replaceChildren();this.buttons={};
    for(const action of PHASE_ACTIONS[phase]||[]){
      const id=entityId(this.instance,'button',`draw_${action}`);if(!id)continue;
      const btn=element('button',tr(this.hass,...ACTIONS[action]),['start','begin','end','save'].includes(action)?'primary':'');
      btn.type='button';btn.addEventListener('click',()=>this.press(action));this.buttons[action]=btn;this.actions.append(btn);
    }
  }
  tick(){
    if(this.closed)return;
    const guide=this.guide;
    if(!guide){this.countdown.textContent='';this.missing.textContent='';this.quality.textContent='';for(const btn of Object.values(this.buttons||{}))btn.disabled=true;return;}
    const now=guide.server_time+Math.max(0,(performance.now()-(this.received??performance.now()))/1000);
    const missing=new Set(guide.missing||[]);
    for(const key of guide.required||[]){
      const state=entityState(this.hass,this.instance,'number',`draw_input_${key}`);
      const ts=state?.attributes?.erfasst_um;
      if(numberState(state)===null||typeof ts!=='number'||now-ts>180||state?.attributes?.eingabefehler)missing.add(key);
    }
    const allowed=new Set(guide.actions||[]);
    const remaining=typeof guide.deadline==='number'?Math.ceil(guide.deadline-now):null;
    this.countdown.textContent=remaining===null?'':remaining>=0?`${tr(this.hass,'Verbleibende Qualitätszeit','Remaining quality time')}: ${Math.floor(remaining/60)}:${String(remaining%60).padStart(2,'0')} min`:tr(this.hass,'Qualitätszeit überschritten','Quality time exceeded');
    this.missing.textContent=missing.size?`${tr(this.hass,'Pflichtwerte fehlen oder sind abgelaufen','Required values missing or expired')}: ${[...missing].map(k=>fieldLabel(this.hass,k)).join(', ')}`:'';
    const optional=(guide.recommended_missing||[]).map(k=>fieldLabel(this.hass,k));
    if(optional.length)this.missing.textContent+=(this.missing.textContent?' · ':'')+`${tr(this.hass,'Für Vorratsreferenz empfohlen','Recommended for reserve reference')}: ${optional.join(', ')}`;
    const quality=QUALITY[guide.quality]||(remaining!==null&&remaining<0?QUALITY.deadline_passed:null);
    this.quality.textContent=quality?tr(this.hass,...quality):remaining!==null&&remaining<=30?tr(this.hass,'Zeitgrenze nähert sich.','Time limit approaching.') : '';
    for(const [action,button] of Object.entries(this.buttons||{})){
      const state=entityState(this.hass,this.instance,'button',`draw_${action}`);
      button.disabled=!!this.pending||!allowed.has(action)||!state||state.state==='unavailable'||(['start','save'].includes(action)&&missing.size>0);
    }
  }
  async press(action){
    if(this.closed||this.pending||this.buttons?.[action]?.disabled||!this.guide?.actions?.includes(action))return;
    if(action==='abort'&&!window.confirm(tr(this.hass,'Messreihe abbrechen? Die bisherigen Messungen bleiben gespeichert, werden aber nicht zum Lernen verwendet. Wasser vorher abstellen.','Abort the session? Existing readings are retained but excluded from learning. Close the tap first.')))return;
    const id=entityId(this.instance,'button',`draw_${action}`);if(!id)return;
    this.pending=true;this.error.textContent='';this.tick();
    try {await this.hass.callService('button','press',{entity_id:id});}
    catch(error){if(!this.closed)this.error.textContent=error?.message||tr(this.hass,'Aktion fehlgeschlagen','Action failed');}
    finally {this.pending=false;this.tick();}
  }
}
