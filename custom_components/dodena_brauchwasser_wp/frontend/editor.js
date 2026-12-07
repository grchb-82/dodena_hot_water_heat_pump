/** Visual card editor. Store the immutable config-entry id, not an entity name. */
import { discover, eligibleInstances, cardName, tr, element, localPath, STYLE } from './shared.js?v=0.1.18';
export const EDITOR_TAG='dodena-hot-water-card-editor';
class DodenaEditor extends HTMLElement {
  constructor(){super();this.attachShadow({mode:'open'});this.config={};this.instances=[];this.generation=0;}
  setConfig(config){this.config={...config};this.kind=this.kind||config.type?.replace('custom:dodena-hot-water-','').replaceAll('-','_');this.render();this.refresh();}
  set hass(value){this._hass=value;this.refresh();}
  connectedCallback(){this.render();this.refresh();}
  disconnectedCallback(){this.generation++;}
  async refresh(){
    if(!this.isConnected||!this._hass||this.loading)return;
    const generation=this.generation;this.loading=true;
    try{
      const instances=await discover(this._hass);if(generation!==this.generation)return;
      const eligible=eligibleInstances(instances,this.kind);const signature=JSON.stringify(eligible.map(i=>[i.entry_id,i.name]));
      if(signature!==this.signature||this.failure){this.signature=signature;this.instances=eligible;this.failure=false;this.render();}
    }catch(_){if(generation===this.generation&&!this.failure){this.failure=true;this.render();}}
    finally{this.loading=false;}
  }
  emit(key,value){
    const next={...this.config};if(value===''||value===false||value===null)delete next[key];else next[key]=value;
    this.config=next;this.dispatchEvent(new CustomEvent('config-changed',{detail:{config:next},bubbles:true,composed:true}));
  }
  render(){
    if(!this.shadowRoot)return;
    const hass=this._hass;const style=element('style',STYLE+`\nlabel{display:grid;gap:6px;margin:12px 0} input,select{box-sizing:border-box;width:100%;padding:10px;font:inherit;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:5px}label.check{display:flex;align-items:center}input[type=checkbox]{width:auto}`);
    const form=element('div');const title=element('strong',`DODENA ${cardName(hass,this.kind)}`);form.append(title);
    const device=element('label',tr(hass,'Gerät','Device'));const select=element('select');
    const auto=element('option',this.instances.length===1?tr(hass,'Automatisch (ein Gerät)','Automatic (one device)'):tr(hass,'Gerät auswählen','Select a device'));auto.value='';select.append(auto);
    for(const instance of this.instances){const option=element('option',instance.name);option.value=instance.entry_id;select.append(option);}
    if(this.config.entry_id&&!this.instances.some(i=>i.entry_id===this.config.entry_id)){const option=element('option',tr(hass,'Ausgewähltes Gerät nicht verfügbar','Selected device unavailable'));option.value=this.config.entry_id;select.append(option);}
    select.value=this.config.entry_id||'';select.addEventListener('change',()=>this.emit('entry_id',select.value));device.append(select);form.append(device);
    if(this.failure)form.append(element('div',tr(hass,'Geräteliste konnte nicht geladen werden. App aktualisieren oder YAML-Export verwenden.','Could not load devices. Reload the app or use the YAML export.'),'warning'));
    const text=element('label',tr(hass,'Kartentitel (optional)','Card title (optional)'));const input=element('input');input.type='text';input.value=this.config.title||'';input.maxLength=120;input.addEventListener('change',()=>this.emit('title',input.value.trim()));text.append(input);form.append(text);
    const check=(key,de,en)=>{const label=element('label',undefined,'check');const input=element('input');input.type='checkbox';input.checked=!!this.config[key];input.addEventListener('change',()=>this.emit(key,input.checked));label.append(input,element('span',tr(hass,de,en)));form.append(label);};
    check('show_logo','DODENA-Logo anzeigen','Show DODENA logo');
    if(['warmwasservorrat','entnahmekalibrierung','uebersicht','temperatur'].includes(this.kind))check('compact','Kompakte Darstellung','Compact layout');
    if(['warmwasservorrat','entnahmekalibrierung'].includes(this.kind))check('hide_details','Zusatzdetails ausblenden','Hide extra details');
    if(this.kind==='warmwasservorrat'){
      const label=element('label',tr(hass,'Dashboard-Pfad zur Entnahmekalibrierung (optional)','Dashboard path to draw-off calibration (optional)'));
      const input=element('input');input.type='text';input.placeholder='/dashboard-warmwasser/entnahme';input.value=this.config.calibration_path||'';
      input.addEventListener('change',()=>{if(input.value&&!localPath(input.value)){input.setCustomValidity(tr(hass,'Nur lokale Home-Assistant-Pfade','Only local Home Assistant paths'));input.reportValidity();return;}input.setCustomValidity('');this.emit('calibration_path',input.value);});label.append(input);form.append(label);
    }
    this.shadowRoot.replaceChildren(style,form);
  }
}
if(!customElements.get(EDITOR_TAG))customElements.define(EDITOR_TAG,DodenaEditor);
