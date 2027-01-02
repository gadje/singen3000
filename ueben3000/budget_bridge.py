"""Carry exact completed/uncertain historical spend into the new durable ledger.

No provider request is made. Read only the explicitly authorized isolated
trial ledger, which is immutable at cutover. Opaque keys and verified cost
metadata only; no response, notation, source or credential bytes transferred.
Do not reset or discard reserved costs when switching ledgers.
"""
from pathlib import Path
import sqlite3,re,os,json
from pipeline import require,ishash,digest,tx
FIELDS=('request_key','source_sha','month','maximum_micros','actual_micros','response_sha')
def validate_record(v):
    require(isinstance(v,dict) and set(v)==set(FIELDS) and ishash(v['request_key']) and ishash(v['source_sha']) and isinstance(v['month'],str) and re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])',v['month']) is not None,'Invalid prior API reservation scope')
    require(type(v['maximum_micros']) is int and 0<v['maximum_micros']<=100_000_000 and (v['actual_micros'] is None or type(v['actual_micros']) is int and 0<=v['actual_micros']<=100_000_000) and (v['response_sha'] is None or ishash(v['response_sha'])),'Invalid prior API cost')
    return v
def snapshot_external(root,scope_sha):
    root=Path(root);require(ishash(scope_sha) and root.is_dir() and not root.is_symlink(),'Expected exact authorized prior private ledger')
    p=root/'pipeline.sqlite3';require(p.is_file() and not p.is_symlink(),'Missing prior ledger')
    # Read-only SQLite, requiring the caller to hold the same exclusive
    # controller lock and prove no other trial writer is active.
    uri=p.resolve().as_uri()+'?mode=ro';db=sqlite3.connect(uri,uri=True,timeout=10);db.row_factory=sqlite3.Row
    try:
        db.execute('BEGIN')
        rows=[validate_record(dict(r)) for r in db.execute('SELECT '+','.join(FIELDS)+' FROM api_reservation ORDER BY request_key LIMIT 10001')]
        require(len(rows)<=10000,'Prior cost receipt too large; isolate without dropping spend')
        # Nested external ledgers would otherwise be omitted or counted twice.
        table=db.execute("SELECT 1 FROM sqlite_master WHERE name='api_external_reservations'").fetchone()
        require(table is None or db.execute('SELECT 1 FROM api_external_reservations LIMIT 1').fetchone() is None,'Prior ledger contains imported spend; needs exact reconciliation')
        return {'format':'ueben-external-api-budget-1','ledger_scope_sha':scope_sha,'records':rows}
    finally:db.close()
def summarize(receipt,month):
    records=[x for x in receipt['records'] if x['month']==month]
    return {'receipt_sha':digest(receipt),'calls':len(records),'actual_micros':sum(x['actual_micros'] or 0 for x in records),'reserved_micros':sum(x['maximum_micros'] if x['actual_micros'] is None else x['actual_micros'] for x in records),'unsettled':sum(x['actual_micros'] is None for x in records)}
def adopt(p,receipt,*,locked_sha):
    require(isinstance(receipt,dict) and set(receipt)=={'format','ledger_scope_sha','records'} and receipt['format']=='ueben-external-api-budget-1' and ishash(receipt['ledger_scope_sha']) and digest(receipt)==locked_sha and isinstance(receipt['records'],list) and len(receipt['records'])<=10000,'Independently locked prior budget receipt required')
    rows=[validate_record(v) for v in receipt['records']]
    keys=[v['request_key'] for v in rows];require(keys==sorted(set(keys)),'Duplicate or unsorted prior reservation')
    scope=receipt['ledger_scope_sha']
    with tx(p.db):
        old=p.db.execute('SELECT receipt_sha FROM api_external_receipts WHERE ledger_scope_sha=?',(scope,)).fetchone()
        if old:
            require(old['receipt_sha']==locked_sha,'Prior ledger cost changed; reconcile instead of altering existing reservations')
            retained=p.db.execute('SELECT '+','.join(FIELDS)+' FROM api_external_reservations WHERE ledger_scope_sha=? ORDER BY request_key',(scope,)).fetchall()
            require([dict(r) for r in retained]==rows,'Imported budget receipt differs')
            return False
        for row in rows:require(not p._api_request_seen(row['request_key']),'Overlapping prior reservation; reconcile without double counting or omission')
        p.db.execute('INSERT INTO api_external_receipts VALUES(?,?)',(scope,locked_sha))
        for row in rows:
            p.db.execute('INSERT INTO api_external_reservations VALUES(?,?,?,?,?,?,?)',(row['request_key'],scope,row['source_sha'],row['month'],row['maximum_micros'],row['actual_micros'],row['response_sha']))
    return True
