import unittest
from contextlib import redirect_stdout,redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from charge_midnight.__main__ import main
from charge_midnight.night_register.service import Desk,roster,sample_pulses,sample_anchors,sample_session,sample_order


def run(path,operation,payload):
    answer=StringIO()
    error=StringIO()
    with patch('sys.stdin',StringIO(json.dumps(payload))),redirect_stdout(answer),redirect_stderr(error):
        code=main(['--db',str(path),'run',operation])
    return code,json.loads(answer.getvalue() or error.getvalue())


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(TemporaryDirectory()))/'service.db'
        self.desk=Desk(self.path)
        for name,value in [('register',roster()),('upload',sample_pulses()),('anchors',sample_anchors())]:
            self.desk.operate(name,value)

    def test_cli_issued_receipt_survives_fresh_process(self):
        code, expected=run(self.path,'authorize',sample_session())
        self.assertEqual(code,0)
        self.assertTrue(expected['created'])
        code, answer=run(self.path,'issue',sample_order())
        self.assertEqual(code,0)
        self.assertEqual(answer['state'],'authorized')
        root=Path(__file__).resolve().parents[1]
        arguments=[sys.executable,'-m','charge_midnight','--db',str(self.path),'run','receipt']
        payload=json.dumps({'program':'B12','receipt':'night-12'})
        process=subprocess.run(arguments,input=payload,capture_output=True,text=True,timeout=3,check=True,
                               env={**os.environ,'PYTHONPATH':str(root/'src')})
        self.assertEqual(json.loads(process.stdout),answer)

    def test_cli_validation_error_never_creates_unauthorized_rows(self):
        for name,payload,expected in [('issue',sample_order(),'unknown authorization'),
                                      ('issue',[],'JSON object'),('unknown',{},'unknown operation')]:
            with self.subTest(name=name,expected=expected):
                code,reply=run(self.path,name,payload)
                self.assertEqual(code,2)
                self.assertIn(expected,reply['error'])
        self.assertEqual(self.desk.operate('receipt',{'program':'B12'})['receipts'],[])
        self.assertEqual(self.desk.operate('hold-board',{'program':'B12'})['holds'],[])

    def test_period_end_and_expiry_eligibility_across_hold_states(self):
        session=sample_session(25)
        self.desk.operate('authorize',session)
        for when,expected in [(59,'collecting'),(60,'reviewable'),(85,'reviewable'),(86,'expired')]:
            state=self.desk.operate('hold-board',{'program':'B12','now':when})
            self.assertEqual(state['sessions'][0]['eligibility'],expected)
        self.desk.operate('issue',sample_order())
        self.assertEqual(self.desk.operate('hold-board',{'program':'B12','now':60})['sessions'][0]['eligibility'],'on_hold')
        self.assertEqual(self.desk.operate('hold-board',{'program':'B12','now':86})['sessions'][0]['eligibility'],'expired')

    def test_reused_receipt_cannot_double_post(self):
        for session in ('charge-12','charge-13'):
            self.desk.operate('authorize',{**sample_session(),'session':session})
        extra=sample_anchors()
        extra['label']='sync-second'
        extra['anchors']=[{**row,'session':'charge-13'} for row in extra['anchors']]
        self.desk.operate('anchors',extra)
        one=self.desk.operate('issue',{**sample_order(3),'receipt':'night-12'})
        self.assertEqual(one['order']['receipt'],'night-12')
        with self.assertRaisesRegex(ValueError,'already assigned'):
            self.desk.operate('issue',{**sample_order(3),'session':'charge-13','receipt':'night-12'})
        reply=self.desk.operate('receipt',{'program':'B12','session':'charge-13'})
        self.assertEqual(reply,{'session':'charge-13','state':'open','hold':None})
        self.assertEqual(self.desk.operate('receipt',{'program':'B12'})['settled_wh'],20)

    def test_requested_allowance_guard_has_separate_rejection(self):
        other={**roster(),'program':'B13','allowance_wh':5}
        self.desk.operate('register',other)
        self.desk.operate('upload',{**sample_pulses(),'program':'B13'})
        self.desk.operate('anchors',{**sample_anchors(),'program':'B13'})
        self.desk.operate('authorize',{**sample_session(),'program':'B13'})
        assessment=self.desk.operate('issue',{**sample_order(2),'program':'B13'})
        self.assertEqual(assessment['state'],'exceeds_allowance')
        self.assertEqual(assessment['observed_wh'],20)
        self.assertEqual(self.desk.operate('receipt',{'program':'B13'})['settled_wh'],0)

    def test_immutable_reference_readable_at_older_evidence(self):
        self.desk.operate('authorize',sample_session())
        first=self.desk.operate('issue',sample_order())
        query={'program':'B12','session':'charge-12'}
        self.assertEqual(self.desk.operate('receipt',{**query,'evidence':2})['receipt'],first)
        self.assertEqual(self.desk.operate('receipt',{**query,'evidence':1})['state'],'unissued')
        self.assertFalse(self.desk.operate('receipt',{**query,'evidence':1})['found_authorization'])
        with self.assertRaisesRegex(ValueError,'immutable'):
            self.desk.operate('authorize',sample_session(25))
        self.assertEqual(self.desk.operate('review',query)['reference']['expected_wh'],20)

    def test_provenance_batches_replay_even_when_order_changes(self):
        previous=self.desk.operate('evidence',{'program':'B12','kind':'anchor'})['records'][0]
        raw=sample_anchors()
        raw['anchors']=list(reversed(raw['anchors']))+[raw['anchors'][0]]
        repeat=self.desk.operate('anchors',raw)
        self.assertEqual(repeat['digest'],previous['digest'])
        self.assertFalse(repeat['inserted'])
        self.assertEqual(repeat['evidence'],2)
        raw['anchors'][0]['utc_second']-=1
        with self.assertRaisesRegex(ValueError,'different contents'):
            self.desk.operate('anchors',raw)
        self.assertEqual(self.desk.operate('evidence',{'program':'B12','ordinal':2})['digest'],previous['digest'])

    def test_source_and_hour_queries_stay_local_to_meter(self):
        body={'program':'B12','meter':'A','period':[40,60]}
        summary=self.desk.operate('usage-detail',{**body,'expected_wh':20})
        self.assertEqual((summary['direction'],summary['whole_pulses']),('deficit',1))
        profile=self.desk.operate('usage-detail',{**body,'by_second':True})
        self.assertEqual([point['time'] for point in profile['seconds']],[48,52,56])
        self.assertEqual(self.desk.operate('schedule',{'program':'B12','second':29})['meters'],{'A':'offline'})
        self.assertEqual(self.desk.operate('schedule',{'program':'B12','second':30})['meters'],{'A':'operating'})
        self.assertEqual(self.desk.operate('audit',body)['summary']['energy_wh'],15)

    def test_epoch_receipt_keeps_counter_restarts_in_scope(self):
        current=sample_pulses()
        current['capture']='restart'
        current['pulses']=[{**current['pulses'][2],'epoch':'boot2','seq':1},
                           {**current['pulses'][2],'revision':2,'discarded':True}]
        self.desk.operate('upload',current)
        visible=self.desk.operate('sequence',{'program':'B12','meter':'A','inventory':True})
        self.assertEqual(visible['epochs'],[{'epoch':'boot1','valid':3,'rejected':1},{'epoch':'boot2','valid':1,'rejected':0}])
        self.desk.operate('anchors',{'program':'B12','label':'sync-restart','anchors':[
            {'meter':'A','epoch':'boot2','source':'clock-west','local_second':56,'utc_second':54,'session':'charge-12'},
            {'meter':'A','epoch':'boot2','source':'clock-east','local_second':58,'utc_second':56,'session':'charge-12'}]})
        self.desk.operate('authorize',sample_session())
        issued=self.desk.operate('issue',sample_order(4))
        self.assertEqual(issued['state'],'authorized')
        self.assertEqual(issued['basis']['summary']['epochs'],{'boot1':3,'boot2':1})
        keys=self.desk.operate('receipt',{'program':'B12','session':'charge-12','reading_keys':True})['reading_keys']
        self.assertEqual(keys,[['boot1',1],['boot1',2],['boot1',4],['boot2',1]])

    def test_identical_epoch_names_in_other_meters_do_not_contaminate(self):
        config=roster()
        config['meters'].append({'meter':'B','origin':'separate','pulse_wh':4,'availability':[[30,90]]})
        config['program']='DUAL'
        self.desk.operate('register',config)
        records=sample_pulses()['pulses']
        combined=records+[{**row,'meter':'B','local_second':row['local_second']-2} for row in records]
        self.desk.operate('upload',{'program':'DUAL','capture':'two-controllers','pulses':combined})
        for meter, wh, retained in [('A',15,3),('B',16,4)]:
            query={'program':'DUAL','meter':meter,'period':[40,60]}
            result=self.desk.operate('audit',query)
            self.assertEqual(result['summary']['energy_wh'],wh)
            self.assertEqual(result['summary']['pulses'],retained)
            self.assertEqual(len(self.desk.operate('sequence',query)['epochs']),1)

    def test_witness_disagreement_remains_recorded_after_receipt(self):
        self.desk.operate('authorize',sample_session())
        posted=self.desk.operate('issue',sample_order())
        raw=sample_anchors()
        raw['label']='third-clock'
        raw['anchors']=[dict(raw['anchors'][0],source='clock-south',utc_second=41)]
        self.desk.operate('anchors',raw)
        reopened=Desk(self.path)
        query={'program':'B12','meter':'A','provenance':True}
        provenance=reopened.operate('clock',query)
        self.assertEqual(provenance['cross_source_conflicts'][0]['sources'],{'clock-south':[41],'clock-west':[42]})
        saved=reopened.operate('receipt',{'program':'B12','receipt':'night-12'})
        self.assertEqual(saved,posted)
