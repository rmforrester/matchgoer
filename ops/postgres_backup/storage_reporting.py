"""Pure presentation of authoritative storage observations; never probes or changes storage."""
from datetime import datetime, timedelta
from math import isfinite

PROJECT = '38e29e99-af66-49d7-afe1-5c8c4a99ca83'
ENVIRONMENT = 'f38d1bc9-55ad-46ca-bc33-4fe27786a124'
SERVICE = 'f4a3e7e3-d6fc-4989-b847-20c4ed162c49'
VOLUME = 'cd9e8065-62f2-425a-aa74-80f5c1551d6f'
INSTANCE = '9ca3c174-0fb2-42e3-bc04-000eecf5027f'


def collect(query, now):
    """One fixed read-only query. Capacity from instance; usage from timestamped metrics."""
    import math
    q = '''query Storage($p:String!,$e:String!,$s:String!,$v:String!,$i:String!,$start:DateTime!){
      volumeInstance(id:$i){id sizeMB volumeId serviceId environmentId}
      metrics(projectId:$p,environmentId:$e,serviceId:$s,volumeId:$v,startDate:$start,
              measurements:[DISK_USAGE_GB],sampleRateSeconds:60){measurement values{ts value}}}'''
    data = query(q, dict(p=PROJECT,e=ENVIRONMENT,s=SERVICE,v=VOLUME,i=INSTANCE,
                         start=(now-timedelta(minutes=20)).isoformat()))
    v = data['volumeInstance']
    if (v['id'],v['volumeId'],v['serviceId'],v['environmentId']) != (INSTANCE,VOLUME,SERVICE,ENVIRONMENT):
        raise ValueError('STORAGE_SCOPE_MISMATCH')
    values = [x for m in data['metrics'] if m['measurement']=='DISK_USAGE_GB' for x in m['values']]
    if not values or type(v['sizeMB']) not in (int,float) or v['sizeMB'] <= 0:
        raise ValueError('STORAGE_EVIDENCE_UNAVAILABLE')
    latest = max(values,key=lambda x:x['ts'])
    at = datetime.fromtimestamp(latest['ts'],now.tzinfo)
    if not timedelta(0) <= now-at <= timedelta(minutes=15):
        raise ValueError('STORAGE_METRIC_STALE')
    if type(latest['value']) not in (int,float) or not math.isfinite(latest['value']) or latest['value'] < 0:
        raise ValueError('STORAGE_METRIC_INVALID')
    return dict(source='RAILWAY_VOLUME_AND_DISK_METRIC',volume_id=VOLUME,environment_id=ENVIRONMENT,
                observed_at_utc=now.isoformat(),capacity_observed_at_utc=now.isoformat(),
                usage_observed_at_utc=at.isoformat(),capacity_bytes=v['sizeMB']*1_000_000,
                used_bytes=latest['value']*1_000_000_000)


def report(backup, now, env=None):
    """Reuse optional existing read access and one existing-bucket status object; no new credential."""
    import os, json, urllib.request
    env = os.environ if env is None else env
    token = env.get('RAILWAY_TOKEN')
    if not token:
        return dict(status='UNVERIFIED',evidence_reason='READ_ACCESS_UNAVAILABLE',
                    action='Authoritative Railway read access unavailable; no capacity pass claimed.')
    def query(document,variables):
        request = urllib.request.Request('https://backboard.railway.com/graphql/v2',
            data=json.dumps(dict(query=document,variables=variables)).encode(),method='POST',
            headers={'Project-Access-Token':token,'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=15) as response:
            raw=response.read(131073)
        if len(raw)>131072:raise ValueError('STORAGE_RESPONSE_OVERSIZED')
        result=json.loads(raw)
        if result.get('errors'):raise ValueError('STORAGE_AUTHORITY_UNAVAILABLE')
        return result['data']
    try: observation=collect(query,now)
    except Exception as error:
        code=str(error) if isinstance(error,ValueError) else ''
        allowed={'STORAGE_METRIC_STALE','STORAGE_METRIC_INVALID','STORAGE_SCOPE_MISMATCH',
                 'STORAGE_EVIDENCE_UNAVAILABLE','STORAGE_AUTHORITY_UNAVAILABLE','STORAGE_RESPONSE_OVERSIZED'}
        return dict(status='UNVERIFIED',evidence_reason=code if code in allowed else 'AUTHORITY_REQUEST_UNAVAILABLE',
                    action='Authoritative Railway metric unavailable or stale; inspect receipt.')
    result=assess(observation,None,now)
    result['freshness_seconds']=(now-stamp(observation['usage_observed_at_utc'])).total_seconds()
    result['observation']=observation
    # Single bounded non-PII status object, using existing private R2, not a new persistence service.
    key=backup.PREFIX+'status/postgres-storage-observation.json'
    try:
        c=backup.config(require_recipient=False);s3=backup.client(c);bucket=c['BACKUP_R2_BUCKET'];etag=None;previous=None
        try:
            response=s3.get_object(Bucket=bucket,Key=key);body=response['Body']
            try: raw=body.read(16385)
            finally: body.close()
            if len(raw)>16384:raise ValueError('STORAGE_PRIOR_OVERSIZED')
            saved=json.loads(raw);etag=response['ETag']
            if saved.get('version')!=1:raise ValueError('STORAGE_PRIOR_INVALID')
            previous=saved['observation']
            if previous.get('volume_id')!=VOLUME or previous.get('environment_id')!=ENVIRONMENT:raise ValueError('STORAGE_PRIOR_SCOPE')
            if stamp(previous['observed_at_utc']) >= now:raise ValueError('STORAGE_OBSERVATION_ORDER')
            if assess(previous,None,stamp(previous['observed_at_utc']))['status']=='UNVERIFIED':raise ValueError('STORAGE_PRIOR_INVALID')
        except Exception as error:
            if not backup.not_found(error):raise
        result=assess(observation,previous,now)
        result.update(observation=observation,freshness_seconds=(now-stamp(observation['usage_observed_at_utc'])).total_seconds())
        guard={'IfMatch':etag} if etag else {'IfNoneMatch':'*'}
        s3.put_object(Bucket=bucket,Key=key,Body=json.dumps(dict(version=1,observation=observation)).encode(),
                      ContentType='application/json',**guard)
        result['comparison_persistence']='UPDATED'
    except Exception:
        result['comparison_persistence']='UNVERIFIED';result['change']=None
    return result


def stamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('OFFSET_REQUIRED')
    return parsed


def assess(observation, previous, now, *, reserve_bytes=256_000_000):
    """256 MB is a proposed safety reserve, not a measured temporary-file peak."""
    unknown = dict(status='UNVERIFIED', action='Obtain a fresh authoritative Railway volume observation.')
    try:
        o = observation or {}
        if o.get('source') not in ('RAILWAY_VOLUME_INSTANCE', 'RAILWAY_VOLUME_AND_DISK_METRIC') or not o.get('volume_id') or not o.get('environment_id'):
            return unknown
        when = stamp(o['observed_at_utc'])
        if not timedelta(0) <= now-when <= timedelta(minutes=15):
            return unknown
        if o['source'] == 'RAILWAY_VOLUME_AND_DISK_METRIC':
            if any(not timedelta(0) <= now-stamp(o[k]) <= timedelta(minutes=15)
                   for k in ('capacity_observed_at_utc', 'usage_observed_at_utc')):
                return unknown
        capacity, used = o['capacity_bytes'], o['used_bytes']
        if any(type(x) not in (int, float) or not isfinite(x) for x in (capacity, used)) or capacity <= 0 or used < 0:
            return unknown
        available = max(0, capacity-used)
        percent = 100*used/capacity
        status = 'RED' if percent >= 95 else 'AMBER' if percent >= 70 else 'GREEN'
        action = ('Expand existing volume promptly.' if percent >= 95 else
                  'Expansion recommended.' if percent >= 85 else
                  'Monitor growth and plan capacity.' if percent >= 70 else 'None.')
        requirement = o.get('known_temporary_requirement_bytes')
        if requirement is not None and (type(requirement) is not int or requirement < 0):
            return unknown
        if requirement is not None and available < requirement:
            status, action = 'RED', 'Available storage is below the evidenced temporary requirement; expand capacity.'
        elif available < reserve_bytes and status != 'RED':
            status, action = 'AMBER', 'Low absolute headroom; expansion recommended.'
        delta = None
        if previous:
            p = previous
            if (all(p.get(k) == o.get(k) for k in ('source', 'volume_id', 'environment_id'))
                    and stamp(p['observed_at_utc']) < when and type(p.get('used_bytes')) in (int, float)
                    and isfinite(p['used_bytes']) and p['used_bytes'] >= 0):
                delta = dict(used_bytes=used-p['used_bytes'],
                             elapsed_hours=(when-stamp(p['observed_at_utc'])).total_seconds()/3600,
                             capacity_changed=p.get('capacity_bytes') != capacity)
        return dict(status=status, action=action, capacity_bytes=capacity, used_bytes=used,
                    nominal_available_bytes=available, utilisation_percent=percent,
                    observed_at_utc=when.isoformat(), change=delta,
                    temporary_requirement='UNVERIFIED' if requirement is None else requirement,
                    available_basis='Railway capacity minus usage; not filesystem f_bavail',
                    proposed_absolute_reserve_bytes=reserve_bytes)
    except (KeyError, TypeError, ValueError, OverflowError):
        return unknown


def lines(result):
    if result.get('status') == 'UNVERIFIED':
        return ['PostgreSQL storage: UNVERIFIED; capacity/used/available/change unavailable.',
                'Storage action: '+result['action']]
    mb = lambda n: f'{n/1_000_000:.2f} MB'
    change = result.get('change')
    change_text = (f'{change["used_bytes"]/1_000_000:+.2f} MB over {change["elapsed_hours"]:.1f}h'
                   + ('; capacity changed' if change['capacity_changed'] else '')) if change else 'UNVERIFIED'
    observed=(result.get('observation')or{}).get('usage_observed_at_utc')or result.get('observed_at_utc')
    return [f'PostgreSQL storage: {result["status"]}; used {mb(result["used_bytes"])}/{mb(result["capacity_bytes"])} '
            f'({result["utilisation_percent"]:.2f}%); nominal available {mb(result["nominal_available_bytes"])}.',
            'Storage observed: '+str(observed)+'; change: '+change_text+'. Temporary working requirement: '+str(result['temporary_requirement'])+'.',
            'Storage action: '+result['action']]
