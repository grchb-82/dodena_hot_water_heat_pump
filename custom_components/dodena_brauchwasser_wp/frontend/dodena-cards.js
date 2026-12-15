/** DODENA Lovelace card picker registration and shared instance lifecycle. */
import { CARD_NAMES, VERSION, STYLE, cardName, tr, german, discover, eligibleInstances, selectInstance, translateNative, nativeCard, element, heading, messageCard, entityId } from './shared.js?v=0.1.20';
import { renderReserve } from './reserve-card.js?v=0.1.20';
import { DrawGuide } from './draw-card.js?v=0.1.20';
import { EDITOR_TAG } from './editor.js?v=0.1.20';

const COMPACT={uebersicht:['select:operation_mode','sensor:temperatur_geschaetzt','sensor:zieltemperatur_effektiv','sensor:restheizdauer','sensor:betriebszustand','sensor:leistung'],temperatur:['sensor:temperatur_geschaetzt','sensor:temperatur_unsicherheit','sensor:zieltemperatur_effektiv','sensor:restheizdauer']};
class DodenaCard extends HTMLElement {
  constructor(){
    super();this.attachShadow({mode:'open'});this.host=element('div');this.shadowRoot.append(element('style',STYLE),this.host);this.generation=0;
  }
  static getStubConfig(){return {};}
  static getConfigElement(){const editor=document.createElement(EDITOR_TAG);editor.kind=this.kind;return editor;}
  setConfig(config){
    if(!config||typeof config!=='object')throw new Error('DODENA card configuration required');
    if(config.entry_id!==undefined&&typeof config.entry_id!=='string')throw new Error('Invalid DODENA device');
    this.config={...config};this.generation++;this.clear();this.host.replaceChildren(messageCard('DODENA · …'));this.requestUpdate();
  }
  set hass(hass){if(this._hass&&this._hass.connection!==hass.connection){this.generation++;this.clear();this.host.replaceChildren(messageCard('DODENA · …'));}this._hass=hass;if(this.native)this.native.hass=hass;if(this.guide)this.guide.update(hass);this.requestUpdate();}
  connectedCallback(){this.requestUpdate();}
  disconnectedCallback(){this.generation++;this.clear();}
  clear(){this.guide?.destroy();this.guide=null;this.native=null;this.signature=null;}
  requestUpdate(){
    if(!this.isConnected||!this._hass||!this.config)return;
    this.dirty=true;if(this.running)return;
    this.running=true;
    // Coalesce state updates and ignore asynchronous results from old configs.
    (async()=>{try{while(this.dirty&&this.isConnected){this.dirty=false;await this.refresh();}}finally{this.running=false;if(this.dirty&&this.isConnected)this.requestUpdate();}})();
  }
  async refresh(){
    const generation=this.generation,hass=this._hass,kind=this.constructor.kind;
    try{
      const instances=await discover(hass);
      if(generation!==this.generation||!this.isConnected||hass.connection!==this._hass.connection)return;
      const current=this._hass;
      const instance=selectInstance(instances,kind,this.config.entry_id);
      if(!instance){
        this.clear();const eligible=eligibleInstances(instances,kind);
        this.host.replaceChildren(messageCard(!this.config.entry_id&&eligible.length>1?tr(current,'Bitte das Gerät im Karteneditor auswählen.','Select the device in the card editor.'):tr(current,'Kein geeignetes oder freigegebenes DODENA-Gerät verfügbar.','No compatible or authorized DODENA device available.')));return;
      }
      if(kind==='warmwasservorrat'){
        const states = Object.entries(instance.ids)
          .filter(([key]) => key.startsWith('sensor:warmwasservorrat_') ||
            key === 'sensor:cold_water_status' || key === 'button:learn_wc_flush')
          .map(([key, id]) => [key, id, key === 'button:learn_wc_flush' ?
            Boolean(current.states[id] && current.states[id].state !== 'unavailable') : current.states[id]?.state]);
        const sig=JSON.stringify([instance.entry_id,instance.name,this.config,german(current),states]);
        if(this.signature!==sig){this.clear();this.signature=sig;this.host.replaceChildren(renderReserve(current,instance,this.config));}
        return;
      }
      if(kind==='entnahmekalibrierung'){
        const sig=JSON.stringify([instance.entry_id,instance.ids,instance.cards[kind],this.config,german(current)]);
        if(this.signature!==sig){this.clear();this.signature=sig;this.guide=new DrawGuide(current,instance,this.config);this.host.replaceChildren(this.guide.element);}
        else this.guide.update(current);
        return;
      }
      let definition=translateNative(instance.cards[kind],current,instance,kind,this.config.title);
      if(this.config.compact&&COMPACT[kind]&&definition.entities){
        const ids=new Set(COMPACT[kind].map(k=>instance.ids[k]).filter(Boolean));definition.entities=definition.entities.filter(r=>ids.has(r.entity));
      }
      const sig=JSON.stringify([definition,instance.entry_id,this.config.show_logo,german(current)]);
      if(sig===this.signature&&this.native){this.native.hass=current;return;}
      this.clear();this.host.replaceChildren(messageCard('DODENA · …'));
      const child=await nativeCard(definition,current);
      if(generation!==this.generation||!this.isConnected||current.connection!==this._hass.connection)return;
      this.signature=sig;this.native=child;child.hass=this._hass;
      if(this.config.show_logo){const header=element('ha-card');const body=element('div',undefined,'body');body.append(heading(current,instance,kind,this.config));header.append(body);this.host.replaceChildren(header,child);}
      else this.host.replaceChildren(child);
    }catch(error){
      if(generation!==this.generation||!this.isConnected)return;
      this.clear();this.host.replaceChildren(messageCard(tr(this._hass,'Karte konnte nicht geladen werden. App vollständig neu laden; bei Bedarf YAML-Export verwenden.','Card could not be loaded. Reload the app; use the YAML export if needed.')));
    }
  }
  getCardSize(){return this.constructor.kind==='warmwasservorrat'?5:this.constructor.kind==='entnahmekalibrierung'?8:4;}
  getGridOptions(){return {columns:12,min_columns:6,rows:'auto'};}
}
window.customCards=window.customCards||[];
for(const kind of Object.keys(CARD_NAMES)){
  const tag=`dodena-hot-water-${kind.replaceAll('_','-')}`;
  if(!customElements.get(tag)){
    class TypedCard extends DodenaCard {}
    TypedCard.kind=kind;customElements.define(tag,TypedCard);
  }
  if(!window.customCards.some(card=>card.type===tag))window.customCards.push({type:tag,name:`DODENA ${cardName(null,kind)}`,description:tr(null,'Automatische DODENA-Gerätezuordnung','Automatic DODENA device discovery'),preview:true});
}
