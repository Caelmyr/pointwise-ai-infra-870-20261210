import unittest
from http.client import HTTPConnection
import json
from tempfile import TemporaryDirectory
from threading import Thread
from pathlib import Path
from charge_midnight.night_register.service import Desk,roster,demo,sample_pulses,sample_anchors,sample_session
from charge_midnight.transport import make_server


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(TemporaryDirectory()))/'desk.sqlite3'
        self.desk=Desk(self.path)

    def test_demo_issues_and_reopens_recorded_clock_receipt(self):
        result=demo(self.desk)
        self.assertEqual(result['recorded_wh'],15)
        self.assertEqual(result['receipt']['state'],'authorized')
        self.assertEqual(result['receipt']['observed_wh'],20)
        self.assertEqual(result['receipt']['basis']['basis'],'witnessed_clock')
        self.assertEqual(result['clock_evidence']['epochs'][0]['offsets']['median'],'2')
        self.assertEqual(Desk(self.path).operate('receipt',{'program':'B12','receipt':'night-12'}),result['receipt'])

    def test_sequence_and_usage_read_different_generations(self):
        demo(self.desk)
        new=sample_pulses()
        new['capture']='retest'
        new['pulses']=[dict(new['pulses'][1],discarded=True,revision=2)]
        self.desk.operate('upload',new)
        base={'program':'B12','meter':'A','period':[40,60]}
        self.assertEqual(self.desk.operate('audit',base)['summary']['energy_wh'],10)
        self.assertEqual(self.desk.operate('audit',{**base,'evidence':1})['summary']['energy_wh'],15)
        self.assertEqual(self.desk.operate('sequence',{**base,'from_evidence':2})['changes'][0]['present'],'discarded')
        self.assertEqual(self.desk.operate('evidence',{'program':'B12','ordinal':3})['label'],'retest')

    def test_validates_inputs_before_creating_an_evidence_revision(self):
        self.desk.operate('register',roster())
        bad=sample_pulses()
        bad['pulses'][0]['meter']='missing'
        with self.assertRaisesRegex(ValueError,'unknown charging'):
            self.desk.operate('upload',bad)
        wrong=sample_anchors()
        wrong['anchors'][0]['utc_second']=-1
        with self.assertRaises(ValueError):
            self.desk.operate('anchors',wrong)
        self.assertEqual(self.desk.operate('evidence',{'program':'B12'})['records'],[])

    def test_clock_provenance_and_reference_can_be_inspected(self):
        demo(self.desk)
        body={'program':'B12','meter':'A'}
        result=self.desk.operate('clock',{**body,'reference':'charge-12'})
        self.assertEqual(result['usable'],2)
        self.assertEqual(set(result['sources']),{'clock-east','clock-west'})
        self.assertEqual(self.desk.operate('clock',{**body,'provenance':True})['cross_source_conflicts'],[])
        self.assertEqual(self.desk.operate('usage-detail',{**body,'by_epoch':True})['epochs'][0]['energy_wh'],20)

    def test_known_service_routes_require_a_document(self):
        self.assertTrue({'audit','clock','issue','receipt'}.issubset(self.desk.routes))
        for operation,data,target in [('missing',{},'unknown operation'),('rate',[],'JSON object')]:
            with self.assertRaisesRegex(ValueError,target):
                self.desk.operate(operation,data)

    def test_http_read_and_write_persist_in_same_database(self):
        server=self.enterContext(make_server('127.0.0.1',0,self.desk))
        worker=Thread(target=lambda:server.serve_forever(poll_interval=.01))
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        client=HTTPConnection(*server.server_address,timeout=2)
        self.addCleanup(client.close)
        for name,data in [('register',roster()),('upload',sample_pulses()),('authorize',sample_session())]:
            client.request('POST','/api/'+name,json.dumps(data))
            reply=client.getresponse()
            self.assertEqual(reply.status,200)
            json.loads(reply.read())
        state=Desk(self.path).operate('review',{'program':'B12','session':'charge-12'})
        self.assertEqual(state['report']['metered_wh'],15)
        self.assertEqual(state['reference']['source'],'central-gate')
