from ..charge_schedule.contracts import Range
from ..pulse_feed.service import select
from .summary import Portion, moments, monotonic, peak, ratio, split, tally_disposition


def retained(program, pulses, meter, period):
    unit = program.lookup(meter)
    selection = select(pulses)
    accepted = []
    excluded_count = 0
    for record in selection.records(meter):
        if period.has(record.second) and unit.allowed(record.second):
            accepted.append(Portion(record.epoch,record.seq,record.second,unit.pulse_wh))
        else:
            excluded_count += 1
    return accepted, {'outside_window':excluded_count, **tally_disposition(selection,meter)}


def report(program, pulses, meter, period):
    rows, excluded = retained(program,pulses,meter,period)
    return {'program':program.name,'meter':meter,'period':period.export(),'basis':'recorded_clock',
            'summary':moments(rows),'excluded':excluded,'sequence_faults':monotonic(rows),
            'pulses':[row.export() for row in rows]}


def compare(program, pulses, reference):
    result = report(program,pulses,reference.meter,reference.period)
    total = result['summary']['energy_wh']
    gap = total - reference.expected_wh
    if result['sequence_faults'] or result['excluded'].get('conflict'):
        status = 'review'
    elif gap:
        status = 'mismatch'
    else:
        status = 'matched'
    return {'session':reference.session,'expected_wh':reference.expected_wh,'metered_wh':total,
            'delta_wh':gap,'state':status,'ratio':ratio(total,reference.expected_wh),'result':result}


def bins(program, pulses, meter, period, step):
    rows, excluded = retained(program,pulses,meter,period)
    return {'buckets':split(rows,period,step),'highest':peak(rows,period,step),'excluded':excluded}


def night_slices(program,pulses,meter,period,divider):
    if not period.begin < divider < period.end:
        raise ValueError('divider must be inside the requested period')
    result, _ = retained(program,pulses,meter,period)
    left = [row for row in result if row.second < divider]
    right = [row for row in result if row.second >= divider]
    return {'before':moments(left),'after':moments(right),'divider':divider}


def range_meet(program, pulses, meter, windows):
    if any(a.overlap(b) for a,b in zip(windows,windows[1:])):
        raise ValueError('report windows overlap')
    unit = program.lookup(meter)
    result = []
    selected = select(pulses).records(meter)
    for period in windows:
        rows = [Portion(row.epoch,row.seq,row.second,unit.pulse_wh)
                for row in selected if period.has(row.second) and unit.allowed(row.second)]
        result.append({'period':period.export(),**moments(rows)})
    return {'meter':meter,'ranges':result,'total_wh':sum(item['energy_wh'] for item in result)}


def masked_effect(program,before,after,meter,period):
    old,old_excluded=retained(program,before,meter,period)
    new,new_excluded=retained(program,after,meter,period)
    first={(row.epoch,row.seq):row for row in old}
    second={(row.epoch,row.seq):row for row in new}
    missing=[first[key].export() for key in sorted(first.keys()-second.keys())]
    appeared=[second[key].export() for key in sorted(second.keys()-first.keys())]
    return {'previous':moments(old),'current':moments(new),'disappeared':missing,'appeared':appeared,
            'previous_excluded':old_excluded,'current_excluded':new_excluded}


def span_by_epoch(program,pulses,meter,period):
    rows,excluded=retained(program,pulses,meter,period)
    slices={}
    for row in rows:
        slices.setdefault(row.epoch,[]).append(row)
    return {'period':period.export(),'excluded':excluded,'epochs':[
        {'epoch':epoch,**moments(entries)} for epoch,entries in sorted(slices.items())]}


def missing_reference(program,pulses,meter,period,expected_wh):
    result=report(program,pulses,meter,period)
    realized=result['summary']['energy_wh']
    unit=program.lookup(meter)
    gap=expected_wh-realized
    steps, remainder=divmod(abs(gap),unit.pulse_wh)
    return {'expected_wh':expected_wh,'recorded_wh':realized,'signed_gap_wh':gap,'whole_pulses':steps,
            'remainder_wh':remainder,'direction':'deficit' if gap>0 else 'surplus' if gap<0 else 'even'}


def compare_presets(program,pulses,meter,period,previous):
    raw=list(pulses)
    old=report(program,raw,meter,previous)['summary']
    current=report(program,raw,meter,period)['summary']
    return {'old_period':previous.export(),'current_period':period.export(),'old':old,'current':current,
            'difference_wh':current['energy_wh']-old['energy_wh']}


def profile(program,pulses,meter,period):
    rows,excluded=retained(program,pulses,meter,period)
    seconds={}
    for item in rows:
        metrics=seconds.setdefault(item.second,{'count':0,'wh':0})
        metrics['count']+=1
        metrics['wh']+=item.watt_hours
    return {'seconds':[{'time':start,**point} for start,point in sorted(seconds.items())],
            'excluded':excluded,'energy_wh':sum(row.watt_hours for row in rows)}
