import unittest
from itertools import permutations
from charge_midnight.pulse_feed.contracts import Pulse,Capture
from charge_midnight.pulse_feed.service import select,trace,pulse_history,revision_change,unwrap_timeline,active_epochs
from charge_midnight.night_register.service import sample_pulses


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.records=[Pulse.decode(item) for item in sample_pulses()['pulses']]

    def test_rank_uses_epoch_and_sequence_identity(self):
        same_sequence=Pulse.decode({**self.records[0].export(),'epoch':'boot2','local_second':74})
        result=select(self.records+[same_sequence])
        self.assertEqual(len(result.records('A')),5)
        self.assertIn(('A','boot1',1),result.usable)
        self.assertIn(('A','boot2',1),result.usable)

    def test_same_revision_conflict_recovers_on_higher_revision(self):
        sample=self.records[0]
        variant=Pulse.decode({**sample.export(),'local_second':51})
        latest=Pulse.decode({**sample.export(),'revision':2,'local_second':50})
        for changes in permutations([sample,variant,latest]):
            self.assertEqual(select(changes).usable[sample.key],latest)
        self.assertEqual(select([sample,variant]).rejected,{sample.key:'conflict'})

    def test_explicit_discard_does_not_fall_back(self):
        raw={**self.records[1].export(),'discarded':True,'revision':2,'local_second':'?'}
        removed=Pulse.decode(raw)
        actual=select(self.records+[removed])
        self.assertNotIn(removed.key,actual.usable)
        self.assertEqual(actual.rejected[removed.key],'discarded')
        self.assertEqual(pulse_history(self.records+[removed],'A','boot1',2)['status'],'discarded')

    def test_consecutive_sequences_do_not_cross_a_reboot(self):
        second=Pulse.decode({**self.records[1].export(),'epoch':'boot2','seq':1,'local_second':56})
        rows=[self.records[0],self.records[2],self.records[3],second]
        result=trace(rows,'A')
        self.assertEqual(result['epochs'][0]['missing'],[[2,2]])
        self.assertEqual(result['epochs'][1]['first'],1)
        self.assertEqual(result['epochs'][1]['missing'],[])
        self.assertEqual(unwrap_timeline(rows,'A')['boot2'][0]['seconds_since_first'],0)

    def test_detect_clock_reversal_in_sequence_order(self):
        late=Pulse.decode({**self.records[1].export(),'revision':2,'local_second':42})
        actual=trace(self.records+[late],'A')
        self.assertEqual(actual['epochs'][0]['regressions'],[[1,2]])
        self.assertEqual(unwrap_timeline(self.records+[late],'A')['boot1'][1]['seconds_since_first'],-6)

    def test_transmission_replay_and_revision_history(self):
        source=sample_pulses()
        replayed={**source,'pulses':list(reversed(source['pulses']))+[source['pulses'][0]]}
        self.assertEqual(Capture.decode(source).digest(),Capture.decode(replayed).digest())
        change=Pulse.decode({**self.records[0].export(),'revision':2,'discarded':True})
        updates=revision_change(self.records,self.records+[change],'A')
        self.assertEqual(updates,[{'epoch':'boot1','seq':1,'previous':self.records[0].export(),'present':'discarded'}])
        self.assertEqual(active_epochs(self.records,'A',52,60),[{'epoch':'boot1','first_seq':2,'last_seq':3,'count':2}])
