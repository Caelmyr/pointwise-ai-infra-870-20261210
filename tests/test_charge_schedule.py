import unittest
from charge_midnight.charge_schedule.contracts import Range,whole
from charge_midnight.charge_schedule.service import plan,schedule,scope,changes,downtime,availability_status,shared_availability
from charge_midnight.night_register.service import roster


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.program=plan(roster())

    def test_availability_has_exclusive_stop(self):
        for second,expected in [(29,'offline'),(30,'operating'),(89,'operating'),(90,'offline'),(100,'outside_program')]:
            with self.subTest(second=second):
                self.assertEqual(availability_status(self.program,'A',second),expected)

    def test_invalid_windows_are_rejected_at_registration(self):
        for values in ([[30,45],[43,50]],[[90,101]],[[20,20]],[]):
            config=roster()
            config['meters'][0]['availability']=values
            with self.subTest(values=values),self.assertRaises(ValueError):
                plan(config)

    def test_exact_integer_cannot_be_replaced_by_bool_or_float(self):
        for value in (True,False,30.0,-1,10**13):
            with self.assertRaises(ValueError):
                whole(value)
        self.assertEqual(Range.read([40,60]).export(),[40,60])

    def test_schedule_clips_and_reports_expected_downtime(self):
        period=scope(self.program,{'period':[20,92]})
        self.assertEqual(schedule(self.program,'A',period)['availability'],[[30,90]])
        self.assertEqual(downtime(self.program,'A',period)['downtime'],[[20,30],[90,92]])
        self.assertEqual(downtime(self.program,'A',period)['seconds'],12)
        self.assertEqual(changes(self.program,period),[{'second':30,'active':['A']},{'second':90,'active':[]}])

    def test_shared_schedules_preserve_noncontiguous_hours(self):
        raw=roster()
        second={**raw['meters'][0],'meter':'B','availability':[[10,35],[50,60]]}
        raw['meters'].append(second)
        result=shared_availability(plan(raw),['B','A'],Range(0,100))
        self.assertEqual(result['available'],[[30,35],[50,60]])
        self.assertEqual(result['seconds'],15)
        with self.assertRaisesRegex(ValueError,'one or more'):
            shared_availability(self.program,[],Range(0,100))

    def test_scope_cannot_include_another_program(self):
        with self.assertRaisesRegex(ValueError,'outside registered'):
            scope(self.program,{'period':[60,105]})
        with self.assertRaisesRegex(ValueError,'unknown'):
            schedule(self.program,'missing',Range(0,100))
