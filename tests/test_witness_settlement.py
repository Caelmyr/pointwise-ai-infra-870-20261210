import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from charge_midnight.night_register.service import Desk, roster


def pulses(rows):
    return {'program': 'B12', 'capture': 'overnight', 'pulses': [
        {'meter': 'A', 'epoch': epoch, 'seq': seq, 'local_second': local, 'revision': 1}
        for epoch, seq, local in rows]}


def marks(label, rows):
    return {'program': 'B12', 'label': label, 'anchors': [
        {'meter': 'A', 'epoch': epoch, 'source': source, 'local_second': local,
         'utc_second': utc, 'session': session}
        for epoch, source, local, utc, session in rows]}


def authorize(wh=20):
    return {'program': 'B12', 'session': 'charge-12', 'meter': 'A', 'source': 'central-gate',
            'period': [40, 60], 'expected_wh': wh, 'expires': 86}


def order(evidence, receipt='night-12', now=65):
    return {'program': 'B12', 'session': 'charge-12', 'receipt': receipt,
            'evidence': evidence, 'now': now}


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / 'witness.sqlite3'
        self.desk = Desk(self.path)
        self.desk.operate('register', roster())

    def test_boundary_shift_settles_witnessed_twenty(self):
        self.desk.operate('upload', pulses([('boot1', 1, 48), ('boot1', 2, 52),
                                            ('boot1', 3, 56), ('boot1', 4, 60)]))
        self.desk.operate('anchors', marks('sync', [
            ('boot1', 'clock-west', 44, 42, 'charge-12'),
            ('boot1', 'clock-east', 60, 58, 'charge-12')]))
        self.desk.operate('authorize', authorize())
        review = self.desk.operate('review', {'program': 'B12', 'session': 'charge-12'})
        self.assertEqual(review['report']['metered_wh'], 15)
        self.assertEqual(review['settlement']['recorded_wh'], 15)
        self.assertEqual(review['settlement']['attributed_wh'], 20)
        self.assertEqual(review['settlement']['state'], 'matched')
        self.assertEqual(review['settlement']['reasons'], ['boundary_shift'])
        issued = self.desk.operate('issue', order(2))
        self.assertEqual(issued['state'], 'authorized')
        self.assertEqual(issued['observed_wh'], 20)
        self.assertEqual([row['utc_second'] for row in issued['basis']['pulses']], [46, 50, 54, 58])
        keys = self.desk.operate('receipt', {'program': 'B12', 'session': 'charge-12',
                                             'reading_keys': True})
        self.assertEqual(keys['reading_keys'], [['boot1', 1], ['boot1', 2], ['boot1', 3], ['boot1', 4]])
        self.assertEqual(Desk(self.path).operate('issue', order(2)), issued)
        self.assertEqual(self.desk.operate('receipt', {'program': 'B12'})['settled_wh'], 20)

    def test_sequence_gap_is_not_reported_as_boundary_shift(self):
        self.desk.operate('upload', pulses([('boot1', 1, 48), ('boot1', 2, 52), ('boot1', 4, 56)]))
        self.desk.operate('anchors', marks('sync', [
            ('boot1', 'clock-west', 44, 44, 'charge-12'),
            ('boot1', 'clock-east', 56, 56, 'charge-12')]))
        self.desk.operate('authorize', authorize())
        result = self.desk.operate('issue', order(2))
        self.assertEqual(result['state'], 'mismatch')
        self.assertEqual(result['observed_wh'], 15)
        self.assertIn('sequence_gap', result['reasons'])
        self.assertNotIn('boundary_shift', result['reasons'])
        trace = self.desk.operate('sequence', {'program': 'B12', 'meter': 'A'})
        self.assertEqual(trace['epochs'][0]['missing'], [[3, 3]])
        board = self.desk.operate('hold-board', {'program': 'B12', 'now': 65})
        self.assertEqual(board['sessions'][0]['eligibility'], 'on_hold')
        self.assertEqual(board['sessions'][0]['hold']['reason'], 'mismatch')
        self.assertEqual(self.desk.operate('receipt', {'program': 'B12'})['settled_wh'], 0)

    def test_unconfirmed_epoch_waits_then_settles_once(self):
        self.desk.operate('upload', pulses([('boot1', 1, 48), ('boot1', 2, 52),
                                            ('boot2', 1, 56), ('boot2', 2, 60)]))
        self.desk.operate('anchors', marks('sync-boot1', [
            ('boot1', 'clock-west', 44, 42, 'charge-12'),
            ('boot1', 'clock-east', 50, 48, 'charge-12')]))
        self.desk.operate('authorize', authorize())
        pending = self.desk.operate('issue', order(2))
        self.assertEqual(pending['state'], 'insufficient_evidence')
        self.assertIsNone(pending['observed_wh'])
        self.assertEqual({row['epoch']: row['status'] for row in pending['ranges']},
                         {'boot1': 'confirmed', 'boot2': 'unconfirmed'})
        board = self.desk.operate('hold-board', {'program': 'B12', 'now': 65})
        self.assertEqual(board['sessions'][0]['eligibility'], 'on_hold')
        self.assertEqual(board['sessions'][0]['hold']['reason'], 'insufficient_evidence')
        self.assertEqual(self.desk.operate('receipt', {'program': 'B12'})['settled_wh'], 0)
        self.desk.operate('anchors', marks('sync-boot2', [
            ('boot2', 'clock-west', 56, 54, 'charge-12'),
            ('boot2', 'clock-east', 60, 58, 'charge-12')]))
        self.assertEqual(self.desk.operate('issue', order(2))['state'], 'stale_evidence')
        issued = self.desk.operate('issue', order(3))
        self.assertEqual(issued['state'], 'authorized')
        self.assertEqual(issued['observed_wh'], 20)
        self.assertEqual(issued['basis']['summary']['epochs'], {'boot1': 2, 'boot2': 2})
        with self.assertRaisesRegex(ValueError, 'already has'):
            self.desk.operate('issue', order(3, receipt='night-13'))
        reopened = Desk(self.path)
        self.assertEqual(reopened.operate('issue', order(3)), issued)
        with ThreadPoolExecutor(max_workers=2) as workers:
            outputs = list(workers.map(lambda _: reopened.operate('issue', order(3)), range(2)))
        self.assertEqual(outputs, [issued, issued])
        self.assertEqual(reopened.operate('receipt', {'program': 'B12'})['settled_wh'], 20)
        self.assertEqual(reopened.operate('receipt', {'program': 'B12', 'receipt': 'night-12'}), issued)
        self.assertEqual(reopened.operate('hold-board', {'program': 'B12'})['holds'], [])
        queue = reopened.operate('hold-board', {'program': 'B12', 'now': 65})
        self.assertEqual(queue['sessions'], [])

    def test_foreign_session_and_primary_source_cannot_confirm(self):
        self.desk.operate('upload', pulses([('boot1', 1, 48), ('boot1', 2, 52),
                                            ('boot1', 3, 56), ('boot1', 4, 60)]))
        self.desk.operate('anchors', marks('sync', [
            ('boot1', 'meter-firmware', 44, 42, 'charge-12'),
            ('boot1', 'clock-west', 60, 58, 'elsewhere')]))
        self.desk.operate('authorize', authorize())
        result = self.desk.operate('issue', order(2))
        self.assertEqual(result['state'], 'insufficient_evidence')
        self.assertEqual(result['ranges'][0]['anchors'], 0)
        self.assertEqual(self.desk.operate('receipt', {'program': 'B12'})['settled_wh'], 0)


if __name__ == '__main__':
    unittest.main()
