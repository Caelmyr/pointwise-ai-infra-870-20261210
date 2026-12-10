from collections import Counter, defaultdict
import json

from .contracts import Pulse, Selection


def select(rows):
    top = {}
    faults = set()
    for pulse in rows:
        old = top.get(pulse.key)
        if old is None or pulse.revision > old.revision:
            top[pulse.key] = pulse
            faults.discard(pulse.key)
        elif pulse.revision == old.revision and pulse != old:
            faults.add(pulse.key)
    usable = {}
    rejected = {}
    for coordinate, pulse in top.items():
        if coordinate in faults:
            rejected[coordinate] = 'conflict'
        elif pulse.discarded:
            rejected[coordinate] = 'discarded'
        else:
            usable[coordinate] = pulse
    return Selection(usable, rejected)


def decode_saved(text):
    return (Pulse.decode(item) for item in json.loads(text))


def trace(rows, meter):
    selected = select(rows)
    groups = defaultdict(list)
    for pulse in selected.records(meter):
        groups[pulse.epoch].append(pulse)
    result = []
    for epoch, ordered in sorted(groups.items()):
        gaps = []
        regressions = []
        for left, right in zip(ordered, ordered[1:]):
            if right.seq > left.seq + 1:
                gaps.append([left.seq+1,right.seq-1])
            if right.second < left.second:
                regressions.append([left.seq,right.seq])
        result.append({'epoch': epoch, 'count': len(ordered), 'first': ordered[0].seq, 'last': ordered[-1].seq,
                       'missing': gaps, 'regressions': regressions})
    return {'meter': meter, 'epochs': result, 'rejected': [
        {'epoch': epoch, 'seq': seq, 'reason': reason}
        for (name, epoch, seq), reason in sorted(selected.rejected.items()) if name == meter]}


def pulse_history(rows, meter, epoch, sequence):
    versions = {pulse for pulse in rows if pulse.key == (meter,epoch,sequence)}
    ranked = sorted(versions,key=lambda pulse:(-pulse.revision,pulse.discarded,pulse.second or 0))
    chosen = select(ranked)
    key = meter,epoch,sequence
    return {'versions': [pulse.export() for pulse in ranked], 'status': chosen.rejected.get(key,
            'usable' if key in chosen.usable else 'no_record')}


def sequence_inventory(selection, meter):
    effective = Counter(pulse.epoch for pulse in selection.records(meter))
    failures = Counter(epoch for name,epoch,_ in selection.rejected if name == meter)
    return [{'epoch': epoch,'valid':effective[epoch],'rejected':failures[epoch]}
            for epoch in sorted(effective.keys() | failures.keys())]


def local_buckets(rows, meter, step):
    selected = select(rows)
    counts = Counter((record.second // step) * step for record in selected.records(meter))
    return [{'begin': begin, 'end': begin+step, 'count': count} for begin,count in sorted(counts.items())]


def revision_change(before,after,meter):
    old=select(before)
    new=select(after)
    result=[]
    identities=old.usable.keys()|old.rejected.keys()|new.usable.keys()|new.rejected.keys()
    for key in sorted(identities):
        name,epoch,sequence = key
        if name != meter:
            continue
        a=old.usable.get(key)
        b=new.usable.get(key)
        previous=a.export() if a else old.rejected.get(key,'unseen')
        present=b.export() if b else new.rejected.get(key,'unseen')
        if previous != present:
            result.append({'epoch':epoch,'seq':sequence,'previous':previous,'present':present})
    return result


def neighboring(rows,meter,epoch,sequence,distance):
    chosen = select(rows)
    covered = [record.export() for record in chosen.records(meter)
               if record.epoch == epoch and abs(record.seq-sequence) <= distance]
    missing=[{'seq':seq,'reason':reason} for (name,boot,seq),reason in sorted(chosen.rejected.items())
             if name==meter and boot==epoch and abs(seq-sequence)<=distance]
    return {'epoch':epoch,'center':sequence,'distance':distance,'pulses':covered,'rejections':missing}


def active_epochs(rows,meter,begin,end):
    selection=select(rows)
    epochs=defaultdict(list)
    for pulse in selection.records(meter):
        if begin<=pulse.second<end:
            epochs[pulse.epoch].append(pulse)
    return [{'epoch':boot,'first_seq':data[0].seq,'last_seq':data[-1].seq,'count':len(data)}
            for boot,data in sorted(epochs.items())]


def unwrap_timeline(rows,meter):
    result={}
    for pulse in select(rows).records(meter):
        timeline=result.setdefault(pulse.epoch,[])
        timeline.append({'seq':pulse.seq,'seconds_since_first':pulse.second-timeline[0]['second'] if timeline else 0,
                         'second':pulse.second})
    return result
