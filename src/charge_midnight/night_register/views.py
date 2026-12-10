from ..charge_schedule import service as schedule
from ..charge_schedule.contracts import Range, token, whole
from ..charge_statement import service as statements
from ..night_storage import service as night
from ..pulse_feed.contracts import Capture
from ..pulse_feed import service as pulses
from ..time_witness.contracts import Anchor, Reference
from ..time_witness import service as witnesses
from ..usage_ledger import service as usage


def name(body):
    return token(body['program'])


def settings(db,body):
    program, current = night.load(db,name(body))
    return program,whole(body.get('evidence',current),0,current)


def register(db,body):
    return night.register(db,schedule.plan(body))


def upload(db,body):
    program,_=settings(db,body)
    capture=Capture.decode(body)
    for pulse in capture.rows:
        program.lookup(pulse.meter)
    return night.push(db,program.name,'pulse',capture.name,capture.text())


def anchors(db,body):
    program,_=settings(db,body)
    batch = body['anchors']
    if type(batch) is not list or not 1 <= len(batch) <= 5000:
        raise ValueError('anchor batch requires 1 through 5000 points')
    points = [Anchor.read(raw) for raw in batch]
    for anchor in points:
        program.lookup(anchor.meter)
    text = '['+','.join(sorted({night.enc(anchor.export()) for anchor in points}))+']'
    return night.push(db,program.name,'anchor',token(body['label']),text)


def authorize(db,body):
    return night.add_reference(db,name(body),Reference.read(body))


def audit(db,body):
    program,evidence = settings(db,body)
    return {'evidence':evidence,**usage.report(program,night.pulses(db,program.name,evidence),
                                             token(body['meter']),schedule.scope(program,body))}


def pulse_trace(db,body):
    program,evidence=settings(db,body)
    rows=night.pulses(db,program.name,evidence)
    meter=program.lookup(token(body['meter'])).code
    if body.get('timeline') is True:
        return {'timeline':pulses.unwrap_timeline(rows,meter)}
    if 'from_evidence' in body:
        earlier=whole(body['from_evidence'],0,evidence)
        return {'changes':pulses.revision_change(night.pulses(db,program.name,earlier),rows,meter)}
    if 'window' in body:
        period=Range.read(body['window'])
        return {'epochs':pulses.active_epochs(rows,meter,period.begin,period.end)}
    if 'distance' in body:
        return pulses.neighboring(rows,meter,token(body['epoch']),whole(body['seq'],1),whole(body['distance']))
    if 'seq' in body:
        return pulses.pulse_history(rows,meter,token(body['epoch']),whole(body['seq'],1))
    if 'seconds_per_bucket' in body:
        return {'buckets':pulses.local_buckets(rows,meter,whole(body['seconds_per_bucket'],1))}
    if body.get('inventory') is True:
        return {'epochs':pulses.sequence_inventory(pulses.select(rows),meter)}
    return pulses.trace(rows,meter)


def inspect_clock(db,body):
    program,evidence=settings(db,body)
    meter=program.lookup(token(body['meter'])).code
    selected=witnesses.filter_anchors(night.anchors(db,program.name,evidence),meter,body.get('epoch'),body.get('session'))
    if 'reference' in body:
        reference,_=night.authorization(db,program.name,token(body['reference']))
        return witnesses.session_correspondence(selected,reference)
    if 'left' in body:
        return witnesses.source_overlap(selected,token(body['left']),token(body['right']))
    if body.get('provenance') is True:
        return {'by_source':witnesses.by_source(selected),'conflicts':witnesses.conflicts(selected),
                'offset_buckets':witnesses.spread_buckets(selected),'reach':witnesses.anchor_reach(selected),
                'cross_source_conflicts':witnesses.conflicts_across_sources(selected),
                'drift':witnesses.pairwise_drift(selected)}
    return witnesses.evidence(program,meter,selected,schedule.scope(program,body))


def usage_detail(db,body):
    program,evidence=settings(db,body)
    meter=token(body['meter'])
    observations=night.pulses(db,program.name,evidence)
    period=schedule.scope(program,body)
    if 'from_evidence' in body:
        earlier=whole(body['from_evidence'],0,evidence)
        return usage.masked_effect(program,night.pulses(db,program.name,earlier),observations,meter,period)
    if 'expected_wh' in body:
        return usage.missing_reference(program,observations,meter,period,whole(body['expected_wh']))
    if 'previous' in body:
        return usage.compare_presets(program,observations,meter,period,schedule.scope(program,{'period':body['previous']}))
    if body.get('by_second') is True:
        return usage.profile(program,observations,meter,period)
    if body.get('by_epoch') is True:
        return usage.span_by_epoch(program,observations,meter,period)
    if 'divider' in body:
        return usage.night_slices(program,observations,meter,period,whole(body['divider']))
    if 'ranges' in body:
        windows=sorted(schedule.scope(program,{'period':window}) for window in body['ranges'])
        return usage.range_meet(program,observations,meter,windows)
    return usage.bins(program,observations,meter,period,whole(body.get('width',10),1))


def calendar(db,body):
    program,evidence=settings(db,body)
    period=schedule.scope(program,body)
    if 'second' in body:
        second=whole(body['second'])
        return {'second':second,'meters':{meter:schedule.availability_status(program,meter,second)
                                         for meter in program.stations}}
    if 'shared' in body:
        return schedule.shared_availability(program,[token(value) for value in body['shared']],period)
    if 'downtime' in body:
        return schedule.downtime(program,token(body['downtime']),period)
    if body.get('by_origin') is True:
        return {'origins':schedule.exposure_by_origin(program,period)}
    if 'compare' in body:
        return schedule.compare_periods(program,token(body['meter']),period,schedule.scope(program,{'period':body['compare']}))
    if 'meter' in body:
        return schedule.schedule(program,token(body['meter']),period)
    return {'evidence':evidence,'changes':schedule.changes(program,period),'channels':schedule.source_channels(program),
            'unit_seconds':schedule.load_surface(program,period)}
