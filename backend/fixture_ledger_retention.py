"""Thirty-day retention ONLY for new, explicitly owned diagnostic ledger attachments.

Never removes a receipt row, publication history, rollback data or an unowned field.
The writer calls this inside its existing final receipt transaction. No provider I/O.
"""
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json

OWNER = 'MATCHGOER_FIXTURE_LEDGER_RETENTION_V1'
KEYS = ('fixture_ledger', 'fixture_movements', 'fixture_departures')
MAX_BATCH = 8
DAYS = 30
MAX_AGGREGATE_BYTES = 256 * 1024


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def timestamp(value):
    d=datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('RETENTION_REQUIRES_OFFSET')
    return d


def mark(coverage):
    c=deepcopy(coverage);ledger=c.get('fixture_ledger')or{}
    if ledger.get('status')!='CHECKED':return c
    snapshot=timestamp(ledger['snapshot_utc'])
    c['fixture_ledger_retention']=dict(owner=OWNER,state='DETAIL',version=1,
        snapshot_utc=snapshot.isoformat(),detailed_until_utc=(snapshot+timedelta(days=DAYS)).isoformat(),
        detail_sha256=digest({k:c[k]for k in KEYS}))
    return c


def compact(receipt,now,*,new_detail_not_persisted=False):
    """Pure, idempotent, hash-guarded transformation; unrelated JSON values stay exact."""
    c=(receipt.get('league_coverage')or{});m=c.get('fixture_ledger_retention')or{}
    if m.get('owner')!=OWNER or m.get('state')!='DETAIL':return receipt
    until=timestamp(m['detailed_until_utc'])
    if now<=until and not new_detail_not_persisted:return receipt
    snapshot=timestamp(m['snapshot_utc'])
    if until!=snapshot+timedelta(days=DAYS) or m.get('version')!=1:
        raise ValueError('RETENTION_CONTRACT_DRIFT')
    if digest({k:c[k]for k in KEYS})!=m['detail_sha256']:
        raise ValueError('RETENTION_PREIMAGE_DRIFT')
    result=deepcopy(receipt);out=result['league_coverage'];ledger=out['fixture_ledger']
    if ledger.get('status')!='CHECKED' or timestamp(ledger['snapshot_utc'])!=snapshot:
        raise ValueError('RETENTION_SNAPSHOT_DRIFT')
    rows=ledger['rows'];by_scope={}
    for row in rows:
        key=(row[1],row[2]);v=by_scope.setdefault(key,dict(stored=0,eligible=0,public=0,unresolved=0))
        v['stored']+=1;v['eligible']+=int(row[6]);v['public']+=int(row[7]);v['unresolved']+=int(row[6]and not row[7])
    header={k:v for k,v in ledger.items()if k not in ('rows','columns')}
    header.update(status='RETAINED_AGGREGATE',detail_row_count=len(rows),detail_rows_sha256=digest(rows),
                  competition_seasons=[dict(league_id=k[0],season=k[1],**v)for k,v in sorted(by_scope.items())])
    out['fixture_ledger']=header
    movements=out['fixture_movements']
    for group in movements.get('categories',{}).values():
        if 'fixture_ids'in group:
            group['fixture_ids_sha256']=digest(group.pop('fixture_ids'))
    # Keep all opening/closing/delta/category counts, status, frame IDs and attribution.
    departures=out['fixture_departures']
    out['fixture_departures']=dict(status='RETAINED_AGGREGATE',count=len(departures),detail_sha256=digest(departures))
    out['fixture_ledger_retention']={**m,'state':'AGGREGATE_ONLY','compacted_at_utc':now.isoformat(),
        'compaction_reason':'NEW_DETAIL_NOT_PERSISTED'if new_detail_not_persisted else 'THIRTY_DAY_RETENTION',
        'aggregate_sha256':digest({k:out[k]for k in KEYS})}
    if len(encoded({k:out[k]for k in (*KEYS,'fixture_ledger_retention')})) > MAX_AGGREGATE_BYTES:
        raise ValueError('RETENTION_AGGREGATE_LIMIT')
    assert {k:v for k,v in receipt.items()if k!='league_coverage'}=={k:v for k,v in result.items()if k!='league_coverage'}
    assert {k:v for k,v in c.items()if k not in (*KEYS,'fixture_ledger_retention')}=={k:v for k,v in out.items()if k not in (*KEYS,'fixture_ledger_retention')}
    return result


# These bound payload inspection independently of the number/size of historical receipts.
CANDIDATE_PAGE = 32
MAX_PAGES = 2
MAX_RETRIES = 64
RETRY_ATTEMPTS = 8
AUDIT_PAGE = 8


def _fresh_progress():
    return dict(owner=OWNER,version=1,cursor=None,retry_ids=[],audit_cursor=None,audit_fence=None)


def _load_progress(connection):
    from sqlalchemy import text
    # Select an ID before asking PostgreSQL to evaluate any receipt JSON.
    heads=connection.execute(text('SELECT run_id FROM fixture_integrity_runs WHERE completed_at IS NOT NULL '
        'ORDER BY completed_at DESC,run_id DESC LIMIT 8')).scalars().all()
    state=None
    for head in heads:
        state=connection.execute(text("SELECT receipt #> '{league_coverage,fixture_retention_execution,progress}' "
            'FROM fixture_integrity_runs WHERE run_id=:id'),dict(id=head)).scalar_one_or_none()
        if state is not None:break
    if state is None:return _fresh_progress()
    state=deepcopy(state)
    if state.get('owner')!=OWNER or state.get('version')!=1:raise ValueError('RETENTION_PROGRESS_VERSION')
    seal=state.pop('seal_sha256',None)
    if seal!=digest(state):raise ValueError('RETENTION_PROGRESS_PREIMAGE')
    ids=state.get('retry_ids')
    if not isinstance(ids,list)or len(ids)>MAX_RETRIES or len(set(ids))!=len(ids):raise ValueError('RETENTION_RETRY_INVALID')
    values=ids+[x for x in [state.get('audit_cursor'),state.get('audit_fence')]if x is not None]
    if any(not isinstance(x,str)or not 0<len(x)<=256 for x in values):raise ValueError('RETENTION_ID_INVALID')
    cursor=state.get('cursor')
    if cursor is not None:
        timestamp(cursor['completed_at'])
        if not isinstance(cursor['run_id'],str)or not 0<len(cursor['run_id'])<=256:raise ValueError('RETENTION_CURSOR_INVALID')
    return state


def apply(connection,coverage,now):
    """ID-first keyset continuation in existing receipt metadata; no global JSON filter.

    The forward cursor visits newly aged records exactly once. A fenced rotating
    primary-key audit revisits late/backdated records. Locked/unprocessed IDs remain
    in a bounded retry list. Every progress change commits with the current receipt.
    """
    from sqlalchemy import text
    original=deepcopy(coverage);saved=_fresh_progress()
    try:
        with connection.begin_nested():
            prior_timeout=connection.execute(text('SHOW statement_timeout')).scalar_one()
            connection.execute(text("SELECT set_config('statement_timeout','2000',true)"))
            saved=_load_progress(connection);state=deepcopy(saved);queue=state['retry_ids'];cutoff=now-timedelta(days=DAYS)
            cursor=state.get('cursor')
            if cursor and timestamp(cursor['completed_at'])>cutoff:raise ValueError('RETENTION_CLOCK_REGRESSION')
            seen=set();count=0;full_reads=0;headers=0;audit=[];selected=0;queue_full=False

            def queued(run_id):
                nonlocal queue_full
                if run_id not in queue:
                    if len(queue)>=MAX_RETRIES:queue_full=True;return False
                    queue.append(run_id)
                return True

            def done(run_id):
                if run_id in queue:queue.remove(run_id)

            def inspect(meta):
                nonlocal count,full_reads,headers
                run_id=meta['run_id']
                if run_id in seen:return True
                seen.add(run_id)
                if meta['completed_at'] is None or meta['completed_at']>=cutoff:done(run_id);return True
                marker=connection.execute(text("SELECT receipt #> '{league_coverage,fixture_ledger_retention}' "
                    'FROM fixture_integrity_runs WHERE run_id=:id'),dict(id=run_id)).scalar_one_or_none();headers+=1
                if not marker or marker.get('owner')!=OWNER or marker.get('state')!='DETAIL':done(run_id);return True
                if now<=timestamp(marker['detailed_until_utc']):return queued(run_id)
                if count>=MAX_BATCH or full_reads>=MAX_BATCH:return queued(run_id)
                row=connection.execute(text('SELECT receipt,receipt::text preimage FROM fixture_integrity_runs '
                    'WHERE run_id=:id FOR UPDATE SKIP LOCKED'),dict(id=run_id)).mappings().one_or_none()
                if row is None:return queued(run_id)
                full_reads+=1;updated=compact(row['receipt'],now)
                if updated==row['receipt']:done(run_id);return True
                changed=connection.execute(text('UPDATE fixture_integrity_runs SET receipt=CAST(:post AS json) '
                    'WHERE run_id=:id AND receipt::text=:pre'),dict(id=run_id,pre=row['preimage'],post=json.dumps(updated)))
                if changed.rowcount!=1:raise ValueError('RETENTION_UPDATE_CONFLICT')
                count+=1;done(run_id);proof=updated['league_coverage']['fixture_ledger_retention']
                audit.append(dict(run_id=run_id,detail_sha256=proof['detail_sha256'],aggregate_sha256=proof['aggregate_sha256']))
                return True

            # Rotate unresolved retries: one locked record cannot monopolise later work.
            retry=queue[:RETRY_ATTEMPTS];del queue[:len(retry)]
            for run_id in retry:
                meta=connection.execute(text('SELECT run_id,completed_at FROM fixture_integrity_runs WHERE run_id=:id'),dict(id=run_id)).mappings().one_or_none()
                if meta is None:queued(run_id)
                elif not inspect(meta):raise ValueError('RETENTION_RETRY_CAPACITY')

            # Only small metadata participates in filtering/sorting/limiting.
            for page in range(MAX_PAGES):
                condition='completed_at < :cutoff';params=dict(cutoff=cutoff)
                cursor=state.get('cursor')
                if cursor:
                    condition+=' AND (completed_at,run_id) > (:at,:id)';params.update(at=timestamp(cursor['completed_at']),id=cursor['run_id'])
                ids=connection.execute(text('SELECT run_id,completed_at FROM fixture_integrity_runs WHERE '+condition+
                    ' ORDER BY completed_at,run_id LIMIT 32'),params).mappings().all();selected+=len(ids)
                for meta in ids:
                    if not inspect(meta):break
                    state['cursor']=dict(completed_at=meta['completed_at'].isoformat(),run_id=meta['run_id'])
                if queue_full or len(ids)<CANDIDATE_PAGE:break

            # A frozen upper key stops the audit chasing an ever-growing history tail.
            if state.get('audit_fence') is None:
                state['audit_fence']=connection.execute(text('SELECT run_id FROM fixture_integrity_runs ORDER BY run_id DESC LIMIT 1')).scalar_one_or_none()
                state['audit_cursor']=None
            fence=state.get('audit_fence')
            if fence is not None:
                params=dict(fence=fence);condition='run_id <= :fence'
                if state.get('audit_cursor') is not None:condition+=' AND run_id > :after';params['after']=state['audit_cursor']
                ids=connection.execute(text('SELECT run_id,completed_at FROM fixture_integrity_runs WHERE '+condition+
                    ' ORDER BY run_id LIMIT 8'),params).mappings().all()
                for meta in ids:
                    if not inspect(meta):break
                    state['audit_cursor']=meta['run_id']
                if not queue_full and (len(ids)<AUDIT_PAGE or state.get('audit_cursor')==fence):
                    state['audit_cursor']=None;state['audit_fence']=None

            condition='completed_at < :cutoff';params=dict(cutoff=cutoff);cursor=state.get('cursor')
            if cursor:condition+=' AND (completed_at,run_id) > (:at,:id)';params.update(at=timestamp(cursor['completed_at']),id=cursor['run_id'])
            more=connection.execute(text('SELECT run_id FROM fixture_integrity_runs WHERE '+condition+
                ' ORDER BY completed_at,run_id LIMIT 1'),params).scalar_one_or_none() is not None
            pending=bool(queue or more or queue_full)
            state['retry_ids']=queue;state['seal_sha256']=digest(state)
            connection.execute(text("SELECT set_config('statement_timeout',:value,true)"),dict(value=prior_timeout))
            result=mark(coverage)
            result['fixture_retention_execution']=dict(status='PENDING'if pending else 'CHECKED',compacted=count,
                detailed_days=DAYS,max_batch=MAX_BATCH,legacy_receipts_untouched=True,compactions=audit,progress=state,
                candidate_ids_selected=selected,header_reads=headers,full_receipts_read=full_reads,
                candidate_page_limit=CANDIDATE_PAGE,max_candidate_pages=MAX_PAGES,audit_page_limit=AUDIT_PAGE)
            if pending:
                result=compact({'league_coverage':result},now,new_detail_not_persisted=True)['league_coverage']
                result.setdefault('fixture_movements',{}).update(status='UNVERIFIED',reason='RETENTION_CATCHUP_PENDING_NO_NEW_DETAIL')
        return result
    except Exception as error:
        try:
            result=mark(original)
            if (result.get('fixture_ledger')or{}).get('status')=='CHECKED':
                result=compact({'league_coverage':result},now,new_detail_not_persisted=True)['league_coverage']
                result['fixture_movements'].update(status='UNVERIFIED',reason='RETENTION_UNAVAILABLE_NO_NEW_DETAIL')
        except Exception:
            result=deepcopy(original);result.update(fixture_ledger=dict(status='UNAVAILABLE',reason='RETENTION_INPUT_INVALID'),
                fixture_movements=dict(status='UNVERIFIED',reason='RETENTION_INPUT_INVALID'),fixture_departures=dict(status='UNAVAILABLE'))
        saved['seal_sha256']=digest(saved)
        result['fixture_retention_execution']=dict(status='UNVERIFIED',reason=type(error).__name__,new_detail_persisted=False,progress=saved)
        return result
