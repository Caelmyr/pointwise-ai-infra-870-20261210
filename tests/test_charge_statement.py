import unittest
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from pathlib import Path
from charge_midnight.night_register.service import Desk,roster,sample_pulses,sample_anchors,sample_session,sample_order


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(TemporaryDirectory()))/'statements.db'
        self.desk=Desk(self.path)
        for action,payload in [('register',roster()),('upload',sample_pulses()),('anchors',sample_anchors())]:
            self.desk.operate(action,payload)

    def test_authorized_receipt_is_stable_and_deduplicated(self):
        self.desk.operate('authorize',sample_session())
        first=self.desk.operate('issue',sample_order())
        self.assertEqual(first['state'],'authorized')
        new=Desk(self.path)
        self.assertEqual(new.operate('issue',sample_order()),first)
        self.assertEqual(new.operate('receipt',{'program':'B12','receipt':'night-12'}),first)
        self.assertEqual(new.operate('receipt',{'program':'B12','session':'charge-12','reading_keys':True})['reading_keys'],
                         [['boot1',1],['boot1',2],['boot1',3]])

    def test_mismatch_records_a_persistent_hold(self):
        self.desk.operate('authorize',sample_session(20))
        result=self.desk.operate('issue',sample_order())
        self.assertEqual(result['state'],'mismatch')
        reopened=Desk(self.path)
        state=reopened.operate('hold-board',{'program':'B12','now':70})
        self.assertEqual(state['sessions'][0]['eligibility'],'on_hold')
        self.assertEqual(state['sessions'][0]['hold']['reason'],'mismatch')
        self.assertEqual(reopened.operate('receipt',{'program':'B12'})['settled_wh'],0)

    def test_deadline_and_stale_revision_are_distinct(self):
        self.desk.operate('authorize',sample_session())
        for change,status in [({'evidence':1},'stale_evidence'),({'now':59},'outside_receipt_window'),({'now':86},'outside_receipt_window')]:
            with self.subTest(change=change):
                actual=self.desk.operate('issue',{**sample_order(),**change})
                self.assertEqual(actual['state'],status)
        self.assertTrue(self.desk.operate('receipt',{'program':'B12','session':'charge-12','schedule':True})['open_from']==60)
        self.assertFalse(self.desk.operate('hold-board',{'program':'B12'})['holds'])

    def test_old_receipt_does_not_recompute_after_evidence_changes(self):
        self.desk.operate('authorize',sample_session())
        first=self.desk.operate('issue',sample_order())
        raw=sample_pulses()
        raw['capture']='correction'
        raw['pulses']=[dict(raw['pulses'][0],revision=2,discarded=True)]
        self.desk.operate('upload',raw)
        review=self.desk.operate('review',{'program':'B12','session':'charge-12'})
        self.assertEqual(review['report']['metered_wh'],10)
        self.assertEqual(review['issued'],first)
        self.assertEqual(self.desk.operate('receipt',{'program':'B12'})['settled_wh'],15)
        with self.assertRaisesRegex(ValueError,'already has'):
            self.desk.operate('issue',sample_order(3))

    def test_concurrent_receipt_creation_returns_one_snapshot(self):
        self.desk.operate('authorize',sample_session())
        with ThreadPoolExecutor(max_workers=2) as workers:
            outputs=list(workers.map(lambda _:self.desk.operate('issue',sample_order()),range(2)))
        self.assertEqual(outputs[0],outputs[1])
        self.assertEqual(self.desk.operate('receipt',{'program':'B12'})['receipts'],['night-12'])
        self.assertTrue(self.desk.operate('receipt',{'program':'B12','session':'charge-12'})['consistent_wh'])

    def test_correcting_a_clock_timestamp_clears_the_original_hold_once(self):
        self.desk.operate('authorize',sample_session(20))
        self.assertEqual(self.desk.operate('issue',sample_order())['state'],'mismatch')
        correction={**sample_pulses(),'capture':'authorized-adjustment'}
        correction['pulses']=[dict(correction['pulses'][-1],revision=2,local_second=59)]
        self.desk.operate('upload',correction)
        self.assertFalse(self.desk.operate('hold-board',{'program':'B12'})['holds'][0]['fresh'])
        self.assertEqual(self.desk.operate('issue',sample_order(3))['state'],'authorized')
        self.assertEqual(self.desk.operate('hold-board',{'program':'B12'})['holds'],[])
