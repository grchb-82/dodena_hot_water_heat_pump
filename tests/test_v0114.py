import test_core
import unittest
from dodena_brauchwasser_wp.uncertainty import assess
from dodena_brauchwasser_wp.dashboard_cards import cards
from dodena_brauchwasser_wp.calibration_card import build_card
from unittest.mock import patch

class Uncertainty(unittest.TestCase):
    def run_assess(self,mode='Waermepumpe',runtime=600,draw=False,validated=True,quality='Validierte Kennlinie / thermisch kombiniert',n=4,pause=False,ref=48):
        model={'validation_band_errors':{'40–50 °C':{'n':n,'max':1.2}}}
        with patch('dodena_brauchwasser_wp.uncertainty.estimate',return_value=ref):
            return assess({'wp_validated':validated},[],model,{'mode':mode,'ts':1000,'compressor_pause':pause},runtime,47.5,quality,draw)
    def test_valid(self):self.assertEqual(self.run_assess()['temperatur_unsicherheit'],1.7)
    def test_draw(self):self.assertIsNone(self.run_assess(draw=True)['temperatur_unsicherheit'])
    def test_standby(self):self.assertIsNone(self.run_assess(mode='Standby')['temperatur_unsicherheit'])
    def test_anlauf(self):self.assertIsNone(self.run_assess(runtime=100)['temperatur_unsicherheit'])
    def test_pause(self):self.assertIsNone(self.run_assess(pause=True)['temperatur_unsicherheit'])
    def test_not_validated(self):self.assertIsNone(self.run_assess(validated=False)['temperatur_unsicherheit'])
    def test_sparse(self):self.assertIsNone(self.run_assess(n=2)['temperatur_unsicherheit'])
    def test_outside(self):self.assertIsNone(self.run_assess(ref=None)['temperatur_unsicherheit'])
    def test_other_band(self):self.assertIsNone(self.run_assess(ref=52)['temperatur_unsicherheit'])
    def test_manual(self):self.assertIsNone(self.run_assess(quality='Manuelle Messung / Referenz')['temperatur_unsicherheit'])

class Dashboard(unittest.TestCase):
    def test_order(self):
        c=build_card('A',['display','L1'],lambda d,k:f'{d}.a_{k}')
        self.assertEqual([r['entity'] for r in c['entities'][:2]],['select.a_operation_mode','switch.a_manual_no_draw'])
        self.assertEqual(sum(r.get('entity')=='switch.a_manual_no_draw' for r in c['entities']),1)
    def test_cards(self):
        c=cards('A',['display'],lambda d,k:f'{d}.a_{k}',{'filter':30},[])
        self.assertEqual(len(c),9)
        self.assertEqual(len(c['kennlinien']['cards']),6)
        self.assertNotIn('number.a_manual_temperature',str(c))
        self.assertIn('sensor.a_temperatur_unsicherheit',str(c))
    def test_generic(self):
        c=cards('B',[],lambda d,k:f'{d}.b_{k}',{},[])
        self.assertEqual(len(c['kennlinien']['cards']),3)
        self.assertIn('number.b_manual_temperature',str(c))
        self.assertNotIn('calibration_number_',str(c))
    def test_missing(self):self.assertEqual(cards('A',[],lambda d,k:None,{},{}).keys(),set())
