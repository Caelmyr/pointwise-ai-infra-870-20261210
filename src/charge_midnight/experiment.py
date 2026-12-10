from .charge_schedule.service import plan
from .night_register.service import roster
from .pulse_feed.contracts import Pulse
from .usage_ledger.service import report


def workload(size):
    from .charge_schedule.contracts import Range

    return plan(roster()),Range(40,60),[Pulse('A','perf',i+1,40+(i//6)%20,1,False) for i in range(size)]


def measure(case):
    program, window, pulses=case
    return report(program,pulses,'A',window)


def variation(case,prng):
    program,window,rows=case
    changed=list(rows)
    prng.shuffle(changed)
    return report(program,changed,'A',window)


def observations(result):
    return result['summary']
