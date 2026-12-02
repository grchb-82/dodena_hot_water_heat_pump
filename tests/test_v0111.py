"""V0.1.11: representative curves, coverage, one room input, compatibility registry."""
import test_core
import copy
import math
import sys
import types
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from xml.etree import ElementTree
from dodena_brauchwasser_wp.const import DEFAULTS, DOMAIN
from dodena_brauchwasser_wp.coverage import (balanced_weights,sparse_floors,room_data_ok,temperature_coverage,band_errors,request_hint)
from dodena_brauchwasser_wp.curve_fit import fit_shape,fit_curve,measurement_weight
from dodena_brauchwasser_wp.learning import provisional_details,train_report
from dodena_brauchwasser_wp.model import predict
from dodena_brauchwasser_wp.profile_loader import resolve,single_room_settings
from dodena_brauchwasser_wp.environment import sample,comparison
from dodena_brauchwasser_wp.quality import valid_fit
from dodena_brauchwasser_wp.entity_visibility import retire,compatibility_visibility
from dodena_brauchwasser_wp.charts import heating_chart
from dodena_brauchwasser_wp.calibration_card import build_card
from dodena_brauchwasser_wp.extended_calibration import parse_draft,parse_field
BASE=datetime(2026,1,1,tzinfo=timezone.utc)

def row(p,t,cycle=0,i=0,room=11,runtime=None):
    runtime=runtime if runtime is not None else 600+i*300
    return dict(time=(BASE+timedelta(days=cycle,seconds=runtime)).isoformat(),power=p,water=t,room=room,runtime=runtime,mode='Waermepumpe',usable=True)

def screen_rows():
    return [row(249,53,0),row(203,51,1,runtime=242),row(214,51,1,1),row(225,51,1,2),row(225,50,1,3),row(236,49,1,4,12.5),row(201,24,2,1,10.5)]

class Coverage0111(unittest.TestCase):
    def test_weights_conserve_total_and_keep_auto(self):
        data=[row(200,24)]+[row(240+i,50+i/10) for i in range(10)]+[dict(power=281,water=55,room=11,reference_weight=1.)]
        w=balanced_weights(data,measurement_weight)
        self.assertAlmostEqual(sum(w),12.);self.assertEqual(w[-1],1.)
        self.assertGreater(w[0],w[1]);self.assertGreaterEqual(sparse_floors(data)[0],.65)
    def test_sparse_screen_and_reference_weights(self):
        rows=screen_rows();ref=dict(kind='end',power=281,water=55,weight=1.,room=10.5);before=copy.deepcopy(rows)
        m,report=provisional_details(rows,[ref],55)
        self.assertLess(abs(predict(m,rows[-1])-24),5)
        self.assertEqual((m['pmin'],m['pmax']),(201,281));self.assertEqual(m['fit_reference_weight'],1.)
        cold=next(r for r in m['fit_point_weights'] if r['water']==24)
        self.assertGreater(cold['coverage_weight'],1);self.assertGreaterEqual(cold['effective_weight'],.65*cold['coverage_weight']-.000002)
        self.assertEqual(rows,before);self.assertTrue(any('asymptotisch' in r['type'] for r in report));self.assertTrue(all('band_errors' in r for r in report))
        self.assertFalse(any('Raumtemperatur' in r['type'] for r in report))
    def test_old_cold_data_not_dropped(self):
        rows=[row(201,24,0)]+[row(215+i*.5,50+i*.02,1,i) for i in range(40)]
        m,_=provisional_details(rows,[],55)
        self.assertTrue(any(r['water']==24 for r in m['fit_point_weights']));self.assertLessEqual(len(m['fit_point_weights']),24)
    def test_shape_monotone(self):
        for shape in ('exponential','logarithmic'):
            pairs=[]
            for i,p in enumerate(range(200,281,10)):
                x=(p-200)/80; y=24+30*(-math.expm1(-5*x)) if shape=='exponential' else 24+13*math.log1p(5*x)
                pairs.append(row(p,y,0,i))
            m=fit_shape(pairs,shape);self.assertIsNotNone(m)
            self.assertTrue(all(math.isfinite(predict(m,{'power':p})) for p in (0,100,200,280,400,1000)))
            vals=[predict(m,{'power':p}) for p in range(100,401)];self.assertTrue(all(a<=b+1e-8 for a,b in zip(vals,vals[1:])))
            self.assertAlmostEqual(predict(m,pairs[0]),24,delta=2)
    def test_room_gate_ambient_and_independence(self):
        rows=[row(p,24+(p-180)*.35+room-10,i,j,room) for i,room in enumerate((10,13,16)) for j,p in enumerate(range(180,281,20))]
        self.assertTrue(room_data_ok(rows));self.assertFalse(room_data_ok(rows[:10]))
        same_cycle=[dict(r,time=(BASE+timedelta(seconds=r['runtime'])).isoformat()) for r in rows]
        self.assertFalse(room_data_ok(same_cycle));self.assertIsNone(fit_curve(same_cycle,'quadratic',True))
        disjoint=[dict(r,power=r['power']+(r['room']-10)*50) for r in rows]
        self.assertFalse(room_data_ok(disjoint))
    def test_missing_middle_cannot_validate(self):
        rows=[row(200,24)]+[row(230+i,49+i*.5,i+1) for i in range(10)]
        info=temperature_coverage(rows,55)
        self.assertFalse(info['complete']);self.assertEqual([x['n'] for x in info['bands']],[1,0,10])
        self.assertIn('35–45',request_hint(rows,55,40))
        rows.append(dict(row(220,40),reference_weight=1.));self.assertFalse(temperature_coverage(rows,55)['complete'])
    def test_strict_real_and_target_specific(self):
        rows=[row(190+i*15,t,i) for i,t in enumerate((24,29,36,39,48,54))]
        self.assertTrue(temperature_coverage(rows,55)['complete'])
        rows[2]['runtime']=90;self.assertFalse(temperature_coverage(rows,55)['complete'])
        self.assertFalse(temperature_coverage(rows,65)['complete'])
    def test_holdout_coverage_and_real_validation(self):
        rows=[row(180+j*20,t,i,j) for i in range(10) for j,t in enumerate((24,31.5,39,46.5,54))]
        m,reports=train_report(rows,target=55)
        self.assertIsNotNone(m);self.assertTrue(valid_fit(m,rows,55));self.assertTrue(m['validation_coverage']['complete'])
        self.assertTrue(m['validation_band_errors']);self.assertTrue(reports)
        high_holdout=[r for r in rows if r['time']<(BASE+timedelta(days=7)).isoformat() or r['water']>=46]
        self.assertIsNone(train_report(high_holdout,target=55)[0])
        self.assertEqual(train_report(high_holdout,m,target=55)[0],m)
        self.assertFalse(valid_fit(m,high_holdout,55))
    def test_no_claim_for_legacy_fit_without_band_evidence(self):
        rows=[row(180+j*20,t,i,j) for i in range(10) for j,t in enumerate((24,31.5,39,46.5,54))]
        m,_=train_report(rows,target=55);self.assertIsNotNone(m)
        old=dict(m);old.pop('validation_band_errors');self.assertFalse(valid_fit(old,rows,55))
        self.assertFalse(valid_fit(m,rows,65))
    def test_band_error_not_diluted(self):
        data=[row(200,24)]+[row(250,53,i) for i in range(15)];errors=band_errors(data,[10]+[0]*15)
        self.assertEqual(errors['20–30 °C']['mae'],10);self.assertEqual(errors['50–60 °C']['n'],15)
    def test_chart_labels_and_weights(self):
        refs=[dict(kind='end',power=281,water=55,room=11,weight=1.)]
        svg=heating_chart(screen_rows(),refs,None,[],{'raumtemperatur':14.5},DEFAULTS)
        ElementTree.fromstring(svg);self.assertIn(b'Fit-Gewicht',svg)

class InputAndMigration0111(unittest.TestCase):
    def test_numeric_formats_negative_and_empty(self):
        for key in ('display','L1','L2','L3','L4','L5'):
            for value in (54,54.,'54','54,0','54.0'):
                self.assertEqual(parse_field(key,value),54.)
        self.assertEqual(parse_field('L5','-2,1'),-2.1);self.assertEqual(parse_field('L4',0),0.)
        self.assertIsNone(parse_field('L5',''));self.assertEqual(parse_draft({'display':54},['display','L5']),{'display':54.,'L5':None})
        with self.assertRaises(ValueError):parse_draft({'L5':0},['display','L5'])
    def test_single_room_migration_preserves_primary_and_inputs(self):
        original={'room':'sensor.primary','room_upper':'sensor.upper','humidity':'sensor.hum','power':'sensor.power'}
        copy_before=copy.deepcopy(original)
        self.assertEqual(single_room_settings(original),{k:v for k,v in original.items() if k!='room_upper'})
        self.assertEqual(resolve(DEFAULTS,original,{'room_upper':'sensor.other'})['room'],'sensor.primary')
        self.assertNotIn('room_upper',resolve(DEFAULTS,original,{}));self.assertEqual(original,copy_before)
    def test_environment_historical_data_and_primary_only(self):
        historic={'ts':1,'room':11,'room_upper':8,'humidity':65,'power':30};d={'environment_stats':{'cold_seconds':60,'outside_seconds':60,'pauses':[historic.copy()]}}
        a={'ts':100,'mode':'Waermepumpe','room':13,'room_upper':5,'power':230};b={'ts':130,'mode':'Nebenaggregate','room':13,'room_upper':5,'power':30}
        sample(d,None,a,DEFAULTS,False);sample(d,a,b,DEFAULTS,True)
        self.assertEqual(b['air_proxy'],13);self.assertEqual(d['environment_stats']['outside_seconds'],60)
        self.assertEqual(d['environment_stats']['pauses'][0],historic);self.assertNotIn('room_upper',d['environment_stats']['pauses'][1]);self.assertEqual(comparison(d)['primary_room_only_since'],100)
    def test_card_only_one_save_and_clear(self):
        lookup=lambda domain,key:domain+'.'+key
        a=build_card('Ariston',['display','L1','L2','L3','L4','L5'],lookup)
        ids=[r.get('entity') for r in a['entities']];self.assertIn('number.calibration_number_display',ids);self.assertIn('button.extended_save',ids);self.assertIn('button.extended_clear',ids);self.assertNotIn('number.manual_temperature',ids);self.assertNotIn('button.messung_speichern',ids)
        b=build_card('Generic',[],lookup);ids=[r.get('entity') for r in b['entities']];self.assertIn('number.manual_temperature',ids);self.assertNotIn('button.extended_save',ids)
    def test_registry_hides_compatibility_but_not_user_choice(self):
        entries={'number.inst_manual_temperature':types.SimpleNamespace(hidden_by=None),'text.inst_extended_display':types.SimpleNamespace(hidden_by='user'),'sensor.inst_raumtemperatur_oben':types.SimpleNamespace(hidden_by=None),'sensor.other_raumtemperatur_oben':types.SimpleNamespace(hidden_by=None)}
        class Registry:
            def async_get_entity_id(self,domain,integration,uid):return domain+'.'+uid if domain+'.'+uid in entries else None
            def async_get(self,e):return entries.get(e)
            def async_update_entity(self,e,**kw):entries[e].hidden_by=kw['hidden_by']
            def async_remove(self,e):entries.pop(e)
        er=types.SimpleNamespace(async_get=lambda h:Registry(),RegistryEntryHider=types.SimpleNamespace(INTEGRATION='integration'))
        helpers=types.ModuleType('homeassistant.helpers');helpers.entity_registry=er
        with patch.dict(sys.modules,{'homeassistant.helpers':helpers}):
            entry=types.SimpleNamespace(entry_id='inst')
            compatibility_visibility(None,entry,'number','manual_temperature',True)
            self.assertEqual(entries['number.inst_manual_temperature'].hidden_by,'integration')
            compatibility_visibility(None,entry,'number','manual_temperature',False);self.assertIsNone(entries['number.inst_manual_temperature'].hidden_by)
            compatibility_visibility(None,entry,'text','extended_display',True);self.assertEqual(entries['text.inst_extended_display'].hidden_by,'user')
            retire(None,entry,'sensor',('raumtemperatur_oben',));self.assertNotIn('sensor.inst_raumtemperatur_oben',entries);self.assertIn('sensor.other_raumtemperatur_oben',entries)
