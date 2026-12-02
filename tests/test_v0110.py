import test_core
import copy
import csv
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from xml.etree import ElementTree as ET
from dodena_brauchwasser_wp.profile_migration import migrate_references
from dodena_brauchwasser_wp.profile_loader import scoped
from dodena_brauchwasser_wp.operation import migrate
from dodena_brauchwasser_wp.learning import provisional_details, early_valid
from dodena_brauchwasser_wp.model_ranges import range_values
from dodena_brauchwasser_wp.reference_weights import weighted_references
from dodena_brauchwasser_wp.extended_calibration import parse_field,parse_draft,stable_capture
from dodena_brauchwasser_wp.csv_export import export
from dodena_brauchwasser_wp.calibration import import_csv,merge
from dodena_brauchwasser_wp.calibration_card import build_card,write_card
from dodena_brauchwasser_wp.charts import heating_chart
from dodena_brauchwasser_wp.const import DEFAULTS
from dodena_brauchwasser_wp.model import parse_time

PROFILE='ariston_nuos_primo_100'
FIELDS=['display','L1','L2','L3','L4','L5']
BASE=datetime(2026,1,1,tzinfo=timezone.utc)
C={**DEFAULTS,'profile':PROFILE,'legacy_green':False,'power':'sensor.power','energy':'sensor.energy'}
def fixture():
    # Reproduce the reported power/temperature distribution; timestamps are synthetic.
    rows=[dict(time=(BASE+timedelta(minutes=i*30)).isoformat(),power=p,water=t,room=r,runtime=runtime,mode='Waermepumpe',usable=True,profile=PROFILE,operation_mode='green',operation_origin='legacy_user_confirmed') for i,(p,t,r,runtime) in enumerate([(249,53,11.5,765),(203,51,11,242),(214,51,11,1874),(225,51,11,3676),(225,50,11,5593),(236,49,12.5,7319),(201,24,10.5,3129)])]
    ref=dict(ts=(BASE+timedelta(hours=5)).timestamp(),kind='end',power=281,water=55,room=10.5,weight=1.,profile='generic',operation_mode='green',confidence='plausible_end',fan_seconds=131.)
    rows.append(dict(time=(BASE+timedelta(hours=6)).isoformat(),water=54,power=0,mode='Standby',room=11,runtime=-1,usable=False,profile=PROFILE,operation_origin='manual',source='extended',display=54,L1=57,L2=55,L3=54,L4=25,L5=15))
    return dict(rows=rows,references=[ref],last_profile=PROFILE,model_profile=PROFILE,legacy_green_migrated=True)

class Migration110(unittest.TestCase):
    def test_existing_confirmed_profile_repair(self):
        d=fixture();raw=copy.deepcopy(d);self.assertEqual(migrate_references(d,C),1)
        self.assertEqual(d['rows'],raw['rows']);r=d['references'][0];self.assertEqual(r['profile'],PROFILE);self.assertEqual(r['profile_original'],'generic');self.assertEqual(r['weight'],1.)
        self.assertEqual({k:r[k] for k in raw['references'][0] if k!='profile'},{k:v for k,v in raw['references'][0].items() if k!='profile'})
        self.assertEqual(migrate_references(d,C),0);self.assertEqual(len(d['references']),1)
    def test_unconfirmed_not_migrated(self):
        d=fixture();d['legacy_green_migrated']=False;self.assertEqual(migrate_references(d,C),0);self.assertEqual(d['references'][0]['profile'],'generic')
    def test_explicit_transition(self):
        d=fixture();d.update(last_profile='generic',legacy_green_migrated=False);d['rows']=[]
        self.assertEqual(migrate_references(d,{**C,'legacy_green':True}),1)
    def test_no_other_profile(self):
        d=fixture();d['references'].append(dict(d['references'][0],profile='ariston_nuos_primo_80'));self.assertEqual(migrate_references(d,C),0)
        self.assertEqual(d['references'][1]['profile'],'ariston_nuos_primo_80')
    def test_sources_changed(self):
        d=fixture();d['reference_profile_sources']={'power':'other','energy':'sensor.energy'};self.assertEqual(migrate_references(d,C),0)
    def test_later_generic_history_not_migrated(self):
        d=fixture();d['references'].append(dict(d['references'][0],ts=(BASE+timedelta(hours=7)).timestamp()))
        self.assertEqual(migrate_references(d,C),1);self.assertEqual(d['references'][1]['profile'],'generic')
        self.assertEqual(migrate_references(d,C),0)
    def test_non_green_reference_not_migrated(self):
        d=fixture();d['references'][0]['operation_mode']='auto';self.assertEqual(migrate_references(d,C),0)
    def test_profile_original_on_legacy_manual_migration(self):
        d={'rows':[{'profile':'generic','water':24},{'profile':'ariston_nuos_primo_80','water':26}]}
        migrate(d,{**C,'legacy_green':True});self.assertEqual(d['rows'][0]['profile_original'],'generic');self.assertEqual(d['rows'][1]['profile'],'ariston_nuos_primo_80')

class Ranges110(unittest.TestCase):
    def test_actual_reference_in_active_fit(self):
        d=fixture();r=scoped(d['rows'],PROFILE);before,_=provisional_details(r,scoped(d['references'],PROFILE),55)
        self.assertEqual(before['pmax'],249);self.assertEqual(migrate_references(d,C),1)
        refs=scoped(d['references'],PROFILE);after,_=provisional_details(r,refs,55);values=range_values(after,r,refs)
        self.assertEqual(after['pmax'],281);self.assertEqual(values['modell_messbereich_manuell'],'201–249 W');self.assertEqual(values['modell_referenzbereich'],'201–281 W');self.assertEqual(values['modell_fitbereich'],'201–281 W')
        self.assertEqual(after['fit_reference_weight'],1.);self.assertEqual(after['fit_reference_inputs'][0]['power'],281)
        self.assertNotEqual(before,after);self.assertEqual(len(d['rows']),8)
        svg=heating_chart(r,refs,None,[],{'raumtemperatur':10.5},C);ET.fromstring(svg);self.assertIn(b'1.00',svg)
    def test_repeated_references_capped(self):
        d=fixture();migrate_references(d,C);r=d['references'][0];refs=[r]*100
        self.assertAlmostEqual(weighted_references(refs,1)[0]['weight'],1/3)
        active,_=provisional_details(d['rows'],refs,55);self.assertEqual(active['fit_reference_groups'],1);self.assertEqual(active['fit_reference_weight'],1.)
    def test_old_validated_fit_support_not_claimed(self):
        d=fixture();migrate_references(d,C);v=range_values(dict(pmin=201,pmax=249,validated_until=1),d['rows'],d['references']);self.assertIsNone(v['modell_fitbereich']);self.assertEqual(v['modell_referenzbereich'],'201–281 W')
    def test_export_provenance_and_legacy_import_safety(self):
        d=fixture();migrate_references(d,C)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'export.csv';export(p,d['rows'],d['references'])
            with p.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f,delimiter=';'))
            self.assertEqual(len(rows),9);r=next(x for x in rows if x['source']=='automatic_end');self.assertEqual(r['profile'],PROFILE);self.assertEqual(r['profile_original'],'generic');self.assertEqual(r['weight'],'1.0');self.assertEqual(r['model_eligible'],'False')
            imported,skipped=import_csv(p);self.assertEqual(imported,[]) # full export is not the legacy import source
            before=copy.deepcopy(d['rows']);p.write_text(f"{before[0]['time']};53;249;11.5;Waermepumpe;765;249;unbekannt;1\n")
            imported,_=import_csv(p);self.assertEqual(merge(d['rows'],imported),0);self.assertEqual(d['rows'],before)

class Input110(unittest.TestCase):
    def test_integer_formats(self):
        for v in (54,54.,'54','54,0','54.0',' 54 '):self.assertEqual(parse_field('display',v),54.)
        self.assertEqual(parse_field('L4','-2,3'),-2.3);self.assertEqual(parse_field('L5','-3.25'),-3.2);self.assertEqual(parse_field('L1','0'),0)
        self.assertEqual(parse_draft({'display':'54','L1':'57','L5':'-3'},FIELDS),{'display':54.,'L1':57.,'L2':None,'L3':None,'L4':None,'L5':-3.})
    def test_invalid_fields(self):
        for v in ('abc','NaN','inf','999',True):
            with self.assertRaisesRegex(ValueError,'display'):parse_field('display',v)
        with self.assertRaisesRegex(ValueError,'L5'):parse_draft({'display':'54','L5':'xxx'},FIELDS)
    def test_capture_all_fields(self):
        s=dict(ts=1000,power=281,mode='Waermepumpe');ctx={'display':dict(s,ts=990),'L4':dict(s,ts=980)}
        self.assertTrue(stable_capture(ctx,s,1000));ctx['L4']['ts']=800;self.assertFalse(stable_capture(ctx,s,1000));ctx['L4'].update(ts=999,power=0);self.assertFalse(stable_capture(ctx,s,1000))
    def test_card_ids_order_and_atomic_write(self):
        def lookup(d,k):return d+'.inst1_'+k
        card=build_card('Testgerät',FIELDS,lookup);entities=[r['entity'] for r in card['entities'] if 'entity' in r];texts=[e for e in entities if e.startswith('number.inst1_calibration_number_')]
        self.assertEqual(texts,['number.inst1_calibration_number_'+k for k in FIELDS]);self.assertEqual(entities[entities.index(texts[-1])+1],'button.inst1_extended_save')
        self.assertFalse(any('extended_' in r.get('entity','') or 'calibration_number_' in r.get('entity','') for r in build_card('Generic',[],lookup)['entities']))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'card.yaml';write_card(path,card);self.assertEqual(json.loads(path.read_text()),card);self.assertEqual(list(Path(tmp).iterdir()),[path])
