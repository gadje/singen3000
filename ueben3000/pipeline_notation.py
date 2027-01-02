"""Durable exact-source layout and transcription stage adapters.

A confirmed layout may be reused from an authorized existing score. Fresh
scope/proposals require independent evidence; no unreviewed manifest is
promoted by this module. The paid provider must be stage-fenced and have an
explicit budget. Retain every pass, including structural failures. Localize
Astra work to disputed lane/bar regions rather than retrying the whole score.
"""
import json,tempfile
from pathlib import Path
from pipeline import GATES,require,ishash,digest,tx
from pipeline_intake import source_manifest,inspect_pdf,encoded
from gpt_score import validate_manifest,prepare,load_prepared,write_json
from gpt_notation import SOL,ASTRA,InvalidDraft,sha,obj,arr,NUM,STR
from gpt_provider import ProviderBudgetStop
from gpt_real_benchmark import norm,PROMPT,SCHEMA,full_tie_consensus
from gpt_real_resume import consensus
from localized_review import reviewed_bands,make_local

def receipt(p,claim,artifact):
    p.complete(claim['job'],claim['stage'],claim['token'],{'job':claim['job'],'stage':claim['stage'],'input_sha':claim['input_sha'],'artifact_sha':artifact,'checks':{k:True for k in GATES[claim['stage']]}})
def dependency(p,job,stage):
    row=p.stage(job,stage);require(row['state']=='done','Required stage not complete');r=json.loads(row['receipt']);require(digest(r)==row['receipt_sha'],'Stage receipt differs');return json.loads(p.artifact(r['artifact_sha']).read_text())
def hold(p,claim,reason,hashes):
    h=p.put_artifact(encoded({'format':'ueben-review-evidence-1','job':claim['job'],'stage':claim['stage'],'input_sha':claim['input_sha'],'artifacts':sorted(set(hashes)),'reason':reason}));return p.hold(claim['job'],claim['stage'],claim['token'],h)

def do_layout_from_manifest(p,claim,scope_sha):
    """Use a trusted exact-edition layout receipt, not a bare GPT proposal."""
    require(claim['stage']=='layout','Wrong layout claim');p.owned(claim['job'],'layout',claim['token']);_,source=source_manifest(p,claim['job']);scope=json.loads(p.artifact(scope_sha).read_text())
    require(set(scope)=={'format','source_sha','manifest','page_roles','staff_bands','scope_evidence_sha'} and scope['format']=='ueben-layout-reviewed-1' and scope['source_sha']==source['source_sha'],'Missing exact source layout evidence')
    m=validate_manifest(scope['manifest']);require(m['source_sha256']==source['source_sha'],'Layout source differs')
    proof=json.loads(p.artifact(scope['scope_evidence_sha']).read_text());require(proof=={'format':'ueben-layout-evidence-1','source_sha':source['source_sha'],'manifest_sha':digest(m),'page_roles_sha':digest(scope['page_roles']),'staff_bands_sha':digest(scope['staff_bands']),'method':'verified-existing-source-or-independent-visual-review'},'Layout evidence scope differs')
    pages=inspect_pdf(p.artifact(source['source_sha']));roles=scope['page_roles'];require(isinstance(roles,list) and len(roles)==pages and all(r in ('music','nonmusic') for r in roles) and {i+1 for i,r in enumerate(roles) if r=='music'}=={c['page'] for c in m['chunks']},'Source page coverage incomplete')
    require(isinstance(scope['staff_bands'],list) and len(scope['staff_bands'])==len(m['chunks']),'Staff geometry scope missing')
    with tempfile.TemporaryDirectory(dir=p.root) as d:
        d=Path(d);write_json(d/'manifest.json',m);prepare(p.artifact(source['source_sha']),d/'manifest.json',d/'prepared');_,entries=load_prepared(d/'prepared');chunks=[]
        for entry,bands in zip(entries,scope['staff_bands']):
            spec=entry['spec'];raw=(d/'prepared'/'crops'/f"{entry['index']:04d}.png").read_bytes();h=p.put_artifact(raw);require(h==spec['crop_sha256'],'Crop bytes differ')
            # Missing/uncertain bands deliberately do not allow localized rereading.
            if bands is not None:
                require(isinstance(bands,list) and len(bands)==2,'Require paired staff readings');bands=reviewed_bands(spec,*bands)
            chunks.append({'spec':spec,'crop_sha':h,'bands':bands})
    layout={'format':'ueben-pipeline-layout-1','source_sha':source['source_sha'],'manifest':m,'scope_sha':scope_sha,'chunks':chunks}
    h=p.put_artifact(encoded(layout));receipt(p,claim,h);return h

class PassReader:
    def __init__(self,p,claim,provider):
        self.p=p;self.claim=claim;self.provider=provider
        p.db.execute('''CREATE TABLE IF NOT EXISTS notation_passes(job TEXT NOT NULL,stage TEXT NOT NULL,pass_id TEXT NOT NULL,scope_sha TEXT NOT NULL,artifact_sha TEXT NOT NULL,PRIMARY KEY(job,stage,pass_id))''')
    def read(self,spec,raw,model,pass_id,prompt=PROMPT,schema=SCHEMA,*,layout=False,staff=False):
        p,c=self.p,self.claim;p.owned(c['job'],c['stage'],c['token']);require(sha(raw)==spec['crop_sha256'],'Exact source crop differs')
        scope=digest({'model':model,'spec':spec,'prompt':prompt,'schema':schema,'layout':layout,'staff':staff})
        row=p.db.execute('SELECT scope_sha,artifact_sha FROM notation_passes WHERE job=? AND stage=? AND pass_id=?',(c['job'],c['stage'],pass_id)).fetchone()
        if row:
            require(row['scope_sha']==scope,'Stable pass identity conflict');return json.loads(p.artifact(row['artifact_sha']).read_text()),row['artifact_sha']
        if self.provider is None:raise ProviderBudgetStop('No authorized provider or retained pass; exact visual review only')
        # The real provider is bound by the caller to this exact lease and
        # private budget. It can recover a settled response after a crash.
        recovered=self.provider.recover_pass(model,prompt,spec,raw,schema,pass_id,layout=layout)
        if recovered is None:
            self.provider.begin_pass(pass_id);recovered=(self.provider.layout if layout else self.provider)(model,prompt,spec,raw,schema)
        if staff:
            validate=lambda v:staff_geometry(spec,v)
        elif layout:
            from gpt_layout import validate_proposal
            validate=lambda v:validate_proposal(v)
        else:validate=lambda v:norm(spec,v)
        try: normalized=validate(recovered)
        except (InvalidDraft,ValueError,TypeError,KeyError):normalized=None
        r={'pass_id':pass_id,'model':model,'raw':recovered,'normalized':normalized,'valid':normalized is not None};h=p.put_artifact(encoded(r))
        with tx(p.db):
            p.db.execute('INSERT OR IGNORE INTO notation_passes VALUES(?,?,?,?,?)',(c['job'],c['stage'],pass_id,scope,h))
            old=p.db.execute('SELECT scope_sha,artifact_sha FROM notation_passes WHERE job=? AND stage=? AND pass_id=?',(c['job'],c['stage'],pass_id)).fetchone();require(old['scope_sha']==scope and old['artifact_sha']==h,'Concurrent pass differs')
        return r,h

STAFF_SCHEMA=obj({'bands':arr(obj({'lane':STR,'bounds':arr(NUM)})),'issues':arr(STR)})
STAFF_PROMPT="""Only inspect the supplied exact original system crop. Identify each
named vocal staff's complete vertical band including notes, key, clef,
lyrics and associated markings. Give [top,bottom] in integer ten-thousandths
of the image height. Preserve top-to-bottom lane order and include no score
content other than geometry. If lanes overlap ambiguously, are missing or
cannot be identified reliably, report issues rather than guessing."""
def staff_geometry(spec,v):
    require(isinstance(v,dict) and set(v)=={'bands','issues'} and v['issues']==[] and isinstance(v['bands'],list),'Unresolved staff geometry')
    rows=v['bands'];require([x.get('lane') for x in rows]==spec['lanes'] and all(set(x)=={'lane','bounds'} for x in rows),'Missing or reordered staff geometry')
    result={x['lane']:x['bounds'] for x in rows}
    # Use the same exact independent geometry validator for each reading.
    validation_spec={'format':'ueben-transcription-chunk-1','source_sha256':spec['source_sha256'],'crop_sha256':spec['crop_sha256'],'page':spec['page'],'bars':[{'bar':1,'quarters_numerator':4,'quarters_denominator':1}],'lanes':spec['lanes'],'source_reviewed_for_transcription':True,'render_permission_confirmed':True}
    reviewed_bands(validation_spec,result,result);return result

def obtain_bands(reader,spec,raw,index):
    from gpt_layout import validate_page_spec
    scope=validate_page_spec({'format':'ueben-layout-page-1','source_sha256':spec['source_sha256'],'crop_sha256':spec['crop_sha256'],'page':spec['page'],'lanes':spec['lanes'],'previous_meter':None,'render_permission_confirmed':True});passes=[];hashes=[]
    for k in (1,2):
        r,h=reader.read(scope,raw,SOL,f'system:{index}:staff-geometry:{k}',STAFF_PROMPT,STAFF_SCHEMA,layout=True,staff=True);passes.append(r);hashes.append(h)
    if not all(r['valid'] for r in passes):return None,hashes
    try:return reviewed_bands(spec,passes[0]['normalized'],passes[1]['normalized']),hashes
    except (InvalidDraft,ValueError,TypeError,KeyError):return None,hashes

def lyric_typography(events):
    # Straight/right-curly apostrophes represent the same printed syllable.
    # Retain exact original raw readings; never ignore letters, syllable
    # boundaries, rests, timing, pitch or tie values.
    return [{**e,'l':e['l'].replace('’',"'") if isinstance(e['l'],str) else e['l']} for e in events]

def equivalent_notation(value):
    return {'bars':[{'bar':b['bar'],'lanes':[{'lane':l['lane'],'events':lyric_typography(l['events'])} for l in b['lanes']]} for b in value['bars']],'issues':value['issues']}

def parent_cells(spec,reading):
    """Retain independently normalizable cells; never ignore an issue.

    A whole system can fail because of one explicit bar/lane ambiguity.
    Only exact complete raw coverage and structured, in-scope issues permit
    this diagnostic split. An unlocalized issue rejects the whole reading.
    Global tie continuity and separate reference verification remain gates.
    """
    raw=reading.get('normalized') if reading.get('valid') else reading.get('raw')
    if not isinstance(raw,dict) or set(raw)!={'bars','issues'}:return {}
    targets={b['bar']:b for b in spec['bars']};lanes=spec['lanes']
    issues=raw['issues'];bars=raw['bars']
    if not isinstance(issues,list) or len(issues)>128 or not isinstance(bars,list) or len(bars)!=len(targets):return {}
    blocked=set()
    for issue in issues:
        if not isinstance(issue,dict) or set(issue)!={'bar','lane','detail'}:return {}
        n,l,detail=issue['bar'],issue['lane'],issue['detail']
        if type(n) is not int or n not in targets or (l is not None and l not in lanes) or not isinstance(detail,str) or not detail.strip():return {}
        blocked.update((n,k) for k in (lanes if l is None else [l]))
    result={}
    for bar,target in zip(bars,spec['bars']):
        if not isinstance(bar,dict) or set(bar)!={'bar','lanes'} or type(bar['bar']) is not int or bar['bar']!=target['bar']:return {}
        cells=bar['lanes']
        if not isinstance(cells,list) or len(cells)!=len(lanes):return {}
        if any(not isinstance(c,dict) or set(c)!={'lane','events'} or not isinstance(c['lane'],str) for c in cells):return {}
        if set(c['lane'] for c in cells)!=set(lanes):return {}
        for cell in cells:
            l=cell['lane'];key=(bar['bar'],l)
            if key in blocked:continue
            local_spec={**spec,'bars':[target],'lanes':[l]}
            try:valid=norm(local_spec,{'bars':[{'bar':bar['bar'],'lanes':[cell]}],'issues':[]})
            except (InvalidDraft,ValueError,TypeError,KeyError):continue
            result[key]=lyric_typography(valid['bars'][0]['lanes'][0]['events'])
    return result

def parent_grid(spec,passes):
    """Only two identical validated, issue-free bar/lane cells are reused."""
    if len(passes)!=2:return {}
    left,right=(parent_cells(spec,p) for p in passes)
    return {k:v for k,v in left.items() if k in right and v==right[k]}

def contiguous(numbers,required):
    out=[]
    for n in numbers:
        if n not in required:continue
        if not out or out[-1][-1]+1!=n:out.append([])
        out[-1].append(n)
    return out

def polyphony_layout(p,job,base=None,scope_sha=None):
    """Derive expanded lanes from an authenticated source review, never change the layout receipt."""
    base=base or dependency(p,job,'layout')
    p.db.execute("CREATE TABLE IF NOT EXISTS notation_polyphony(job TEXT PRIMARY KEY,scope_sha TEXT NOT NULL,correction_sha TEXT NOT NULL)")
    if scope_sha is None:
        row=p.db.execute('SELECT scope_sha FROM notation_polyphony WHERE job=?',(job,)).fetchone()
        if row is None:return base
        scope_sha=row['scope_sha']
    plan=json.loads(p.artifact(scope_sha).read_text())
    require(plan['source_sha']==base['source_sha'],'Polyphony source differs')
    layout=json.loads(json.dumps(base))
    by={x['lane']:x for x in layout['manifest']['lanes']}
    for lane in plan['lanes']:
        parent=by[lane['parent']]
        layout['manifest']['lanes'].append({'lane':lane['lane'],'part':lane['part'],'label':lane['label'],'written_to_sounding_octaves':parent['written_to_sounding_octaves']})
    validate_manifest(layout['manifest'])
    for c in layout['chunks']:
        c['spec']['lanes']=[x['lane'] for x in layout['manifest']['lanes']]
        # geometry belongs to the original printed staves, not expanded voices
        c['bands']=None
    layout['polyphony_scope_sha']=scope_sha
    return layout

def validate_polyphony_plan(base,plan):
    require((set(plan)=={'format','source_sha','crop_sha','method','lanes'} and plan['format']=='ueben-polyphony-scope-1' or set(plan)=={'format','source_sha','crop_sha','method','lanes','previous_scope_sha','draft'} and plan['format']=='ueben-polyphony-scope-2') and plan['source_sha']==base['source_sha'] and plan['method']=='independent-visual-source-review','Unverified independent voice scope')
    require(plan['crop_sha'] in {c['crop_sha'] for c in base['chunks']},'Unknown source crop')
    parents={x['lane']:x for x in base['manifest']['lanes']};bars={x['bar'] for x in base['manifest']['bars']}
    added=[];used=set(parents);parts={x['part'] for x in parents.values()}
    require(isinstance(plan['lanes'],list) and 1<=len(plan['lanes'])<=12-len(parents),'Invalid independent voice count')
    for lane in plan['lanes']:
        require(isinstance(lane,dict) and set(lane)=={'parent','lane','part','label','role','bars'} and lane['parent'] in parents and lane['lane'] not in used and lane['part'] not in parts,'Conflicting independent voice identity')
        require(lane['role'] in ('upper-solo-lower-chorus','lower-solo-upper-chorus','lower-divisi-upper-main','upper-divisi-lower-main'),'Explicit printed voice role required')
        require(isinstance(lane['bars'],list) and lane['bars'] and all(type(b) is int and b in bars for b in lane['bars']) and lane['bars']==sorted(set(lane['bars'])),'Independent voice bars must be exact source scope')
        require(not any(x['parent']==lane['parent'] for x in added),'Only one supplemental line per printed staff currently supported')
        used.add(lane['lane']);parts.add(lane['part']);added.append(lane)
    m=json.loads(json.dumps(base['manifest']))
    for lane in added:
        m['lanes'].append({'lane':lane['lane'],'part':lane['part'],'label':lane['label'],'written_to_sounding_octaves':parents[lane['parent']]['written_to_sounding_octaves']})
    validate_manifest(m)
    anchor=next(c for c in base['chunks'] if c['crop_sha']==plan['crop_sha'])
    require(any(set(l['bars'])&{b['bar'] for b in anchor['spec']['bars']} for l in added),'No independent voice in reviewed hold crop')
    return plan

def historical_scope(p,job,base,layout,index):
    """Reuse the exact plan active when a system was first processed."""
    current=layout
    while current.get('polyphony_scope_sha'):
        plan=json.loads(p.artifact(current['polyphony_scope_sha']).read_text())
        previous=plan.get('previous_scope_sha')
        if not previous:return current,plan
        anchor=next(i for i,c in enumerate(base['chunks']) if c['crop_sha']==plan['crop_sha'])
        if index>=anchor:return current,plan
        current=polyphony_layout(p,job,base,previous)
    return current,None

def append_reviewed_silence(p,result,chunk,base,plan):
    """Extend a prior exact draft only with explicitly reviewed silent lanes."""
    existing=[l['lane'] for l in result['bars'][0]['lanes']]
    wanted=chunk['spec']['lanes']
    if existing==wanted:return norm(chunk['spec'],result)
    allowed=[base['spec']['lanes']]
    if plan:
        q=plan
        while q:
            allowed.append([*base['spec']['lanes'],*[l['lane'] for l in q['lanes']]])
            q=json.loads(p.artifact(q['previous_scope_sha']).read_text()) if q.get('previous_scope_sha') else None
    require(existing in allowed and all(l in wanted for l in existing),'Historical correction has unknown lane scope')
    old_spec={**chunk['spec'],'lanes':existing}
    require(norm(old_spec,result)==result,'Historical normalized draft differs')
    targets={b['bar']:b for b in chunk['spec']['bars']}
    missing=[l for l in (plan or {}).get('lanes',[]) if l['lane'] not in existing]
    require({l['lane'] for l in missing}==set(wanted)-set(existing) and not any(set(l['bars'])&set(targets) for l in missing),'Cannot extend with silence during active independent voice')
    result=json.loads(json.dumps(result))
    for bar in result['bars']:
        for lane in missing:bar['lanes'].append({'lane':lane['lane'],'events':reviewed_rest(targets[bar['bar']])})
    return norm(chunk['spec'],result)

def reported_polyphony(reading):
    # This is ONLY a conservative early hold, never an acceptance or scope
    # inference. An exact reviewed assignment is needed before new calls.
    issues=reading.get('raw',{}).get('issues',[]) if isinstance(reading.get('raw'),dict) else []
    result=set()
    for issue in issues:
        if not isinstance(issue,dict):continue
        detail=issue.get('detail','')
        if not isinstance(detail,str):continue
        detail=detail.lower()
        if gap_kind(detail)=='independent-voice':
            n,l=issue.get('bar'),issue.get('lane')
            if type(n) is int and isinstance(l,str):result.add((n,l))
    return result

def gap_kind(detail):
    """Diagnostic routing only: no model-supplied label establishes truth."""
    d=detail.lower()
    if ('rhythm' in d and ('independent' in d or 'overlap' in d)) or 'polyphon' in d or 'multiple voices' in d:return 'independent-voice'
    if 'tie' in d or 'slur' in d:return 'tie-or-arc'
    if 'unison' in d or 'duplicate' in d:return 'shared-notehead'
    if 'duration' in d or 'tuplet' in d or 'rhythm' in d or 'meter' in d:return 'duration-or-rhythm'
    if 'lyric' in d or 'syllab' in d or 'apostrophe' in d:return 'lyric'
    if 'pitch' in d or 'accidental' in d or 'clef' in d:return 'pitch-or-clef'
    if 'geometry' in d or 'staff' in d or 'measure count' in d or 'lane count' in d:return 'layout-or-coverage'
    return 'unclassified'

def paired_gap_report(spec,passes,hashes):
    """Exact per-cell coverage and typed diagnostic, without changing notes.

    Use structured in-scope issues and deterministic validation failures.
    Raw details remain in their content-addressed source passes; this report
    does not treat arbitrary model text as an instruction or approve a score.
    """
    agreed=parent_grid(spec,passes)
    cells=[parent_cells(spec,p) for p in passes]
    result=[]
    for bar in spec['bars']:
        n=bar['bar']
        for lane in spec['lanes']:
            key=(n,lane)
            if key in agreed:continue
            kinds=set()
            for k,reading in enumerate(passes):
                raw=reading.get('raw')
                if not isinstance(raw,dict):kinds.add('layout-or-coverage');continue
                for issue in raw.get('issues',[]) if isinstance(raw.get('issues'),list) else []:
                    if isinstance(issue,dict) and issue.get('bar')==n and issue.get('lane') in (None,lane) and isinstance(issue.get('detail'),str):kinds.add(gap_kind(issue['detail']))
                if key not in cells[k]:
                    # Classify exact local validator failures, not guessed notes.
                    try:
                        b=next(b for b in raw['bars'] if b['bar']==n)
                        c=next(c for c in b['lanes'] if c['lane']==lane)
                        if any(isinstance(e,dict) and isinstance(e.get('p'),list) and len(e['p'])!=len(set(e['p'])) for e in c['events']):kinds.add('shared-notehead')
                        norm({**spec,'bars':[bar],'lanes':[lane]}, {'bars':[{'bar':n,'lanes':[c]}],'issues':[]})
                    except InvalidDraft as e:kinds.add(gap_kind(str(e)))
                    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):kinds.add('layout-or-coverage')
            if all(key in x for x in cells) and cells[0][key]!=cells[1][key]:
                kinds.add('independent-reading-disagreement')
            if not kinds:kinds.add('unclassified')
            result.append({'bar':n,'lane':lane,'kinds':sorted(kinds),'next':'source-scope-review' if 'independent-voice' in kinds else 'targeted-staff-reread'})
    return {'format':'ueben-notation-gap-scan-1','source_sha':spec['source_sha256'],'crop_sha':spec['crop_sha256'],'pass_hashes':hashes,'agreed_cells':len(agreed),'total_cells':len(spec['bars'])*len(spec['lanes']),'gaps':result}

def preacquire_system_pairs(reader,base):
    """Read independent systems before expensive targeted Astra passes.

    Stop at a budget cap or suspected new independent voice: the latter may
    change later lane scopes, so do not pay for known-inadequate base reads.
    Preserve existing semantic pass IDs and prompts for exact crash recovery.
    This is planning/diagnostics only; localized and reference gates remain.
    """
    p=reader.p; reports=[]
    for i,chunk in enumerate(base['chunks'],1):
        spec=chunk['spec'];raw=p.artifact(chunk['crop_sha']).read_bytes()
        passes=[];hashes=[]
        try:
            for k in (1,2):
                r,h=reader.read(spec,raw,SOL,f'system:{i}:sol:{k}');passes.append(r);hashes.append(h)
        except ProviderBudgetStop:
            # Do not repeat count preflights or reuse an unfinished pass lease.
            # Already committed responses remain available via PassReader.
            reader.provider=None
            break
        report=paired_gap_report(spec,passes,hashes)
        reports.append(p.put_artifact(encoded(report)))
        if any('independent-voice' in g['kinds'] for g in report['gaps']):break
    return reports

def reviewed_rest(target):
    return [{'p':[],'n':target['quarters_numerator'],'d':target['quarters_denominator'],'l':None,'sy':None,'ts':[],'te':[],'u':False}]

def localized_chunk(reader,chunk,index,*,expanded=None,plan=None):
    p=reader.p;spec=chunk['spec'];raw=p.artifact(chunk['crop_sha']).read_bytes();passes=[];hashes=[]
    numbers=[b['bar'] for b in spec['bars']];targets={b['bar']:b for b in spec['bars']};bands=chunk['bands']
    result_spec=(expanded or chunk)['spec']
    active={l['parent']:l for l in (plan or {}).get('lanes',[])}
    # The reviewed hold is the first incomplete system in the sequential
    # transcription. Earlier paid passes retain their original scope. Later
    # split systems get two expanded Sol readings instead of paying to fail
    # the original monophonic schema and then rereading the same staff.
    expanded_pass=bool(plan and chunk['crop_sha']!=plan['crop_sha'] and
        any(set(l['bars'])&set(numbers) for l in active.values()) and
        not p.db.execute("SELECT 1 FROM notation_passes WHERE job=? AND stage=? AND pass_id=?",(reader.claim['job'],reader.claim['stage'],f'system:{index}:sol:1')).fetchone())
    read_spec=result_spec if expanded_pass else spec;prompt=PROMPT
    if expanded_pass:
        prompt+="\nReviewed source has separate independent voices on a single printed stave. Respect these exact bar assignments; earlier/later unison chorus belongs only to the base lane, solo is silent. Preserve a clear outgoing or incoming tie on the source-system boundary. The adjacent system is checked separately, so a clear printed tie does not require an issue merely because its other endpoint lies outside this crop. Flag only genuinely ambiguous arc markings. Each chord pitch list contains DISTINCT pitches: a shared unison notehead with two stems contributes one pitch, not duplicate text entries. The later explicit divided-voice assignment preserves unison membership and ties. If heads have different duration or independent lyrics, do not collapse them."
        for l in active.values():
            if 'solo' in l['role']:
                upper=l['role']=='upper-solo-lower-chorus'
                prompt+=f" Staff {l['parent']}: {'upper' if upper else 'lower'} solo {l['lane']} in bars {sorted(set(l['bars'])&set(numbers))}; {'lower' if upper else 'upper'} chorus {l['parent']}. Every lane must fill the bar exactly with its own notes or rests. Never merge rhythms."
            else:
                upper=l['role'].startswith('upper')
                prompt+=f" Staff {l['parent']}: {'upper' if upper else 'lower'} supplemental divisi {l['lane']} in bars {sorted(set(l['bars'])&set(numbers))}; {'lower' if upper else 'upper'} main voice {l['parent']}. Read independent timings and each printed head, with explicit silent rests in the supplemental lane outside its reviewed active passages. Never duplicate a shared unison or merge overlapping rhythms."
    for k in (1,2):
        r,h=reader.read(read_spec,raw,SOL,f'system:{index}:expanded-sol:{k}' if expanded_pass else f'system:{index}:sol:{k}',prompt);passes.append(r);hashes.append(h)
    grid=parent_grid(read_spec,passes)
    for lane in active.values():
        for n in numbers:
            if n in lane['bars']:
                if not expanded_pass:
                    # Base-staff agreement cannot prove separate voice identity.
                    grid.pop((n,lane['parent']),None)
            else:grid[(n,lane['lane'])]=reviewed_rest(targets[n])
    unsupported=reported_polyphony(passes[0])&reported_polyphony(passes[1])
    if any(l not in active or n not in active[l]['bars'] for n,l in unsupported):return None,hashes
    # Geometry is needed only for a remaining base or active supplemental cell.
    need_geometry=any((n,l) not in grid for n in numbers for l in result_spec['lanes'])
    if need_geometry and bands is None:
        bands,geometry_hashes=obtain_bands(reader,spec,raw,index);hashes+=geometry_hashes
        if bands is None:return None,hashes
    for lane in spec['lanes']:
        split=active.get(lane)
        split_bars=set(split['bars']) if split else set()
        # First resolve polyphonic bars as independent lines in the SAME staff
        # crop. Use new semantic pass IDs; never replay failed monophonic requests.
        for run in contiguous(numbers,{n for n in split_bars if (n,lane) not in grid or (n,split['lane']) not in grid}):
            local=make_local(spec,raw,bands,lane,run)
            local['spec']={**local['spec'],'lanes':[lane,split['lane']]}
            if 'solo' in split['role']:
                upper=split['role']=='upper-solo-lower-chorus'
                local['prompt']+=f"\nThe exact reviewed source scope has two independently timed lines on this ONE printed staff. Read the {'lower' if upper else 'upper'} chorus as {lane}, and the {'upper' if upper else 'lower'} solo as {split['lane']}. Each has its own complete bar-duration sequence, separate lyrics, ties and rests. Include rests for any silence before entry or after joining tutti in the solo line. Assign the unison chorus to {lane}; never duplicate or flatten overlapping rhythms. Preserve any ambiguous chord-head division as an issue."
            else:
                upper=split['role'].startswith('upper')
                local['prompt']+=f"\nRead the independently timed {'upper' if upper else 'lower'} divisi as {split['lane']} and the {'lower' if upper else 'upper'} main voice as {lane}. Each fills its own exact bar duration. Keep the source's note lengths, shared unison membership and voice transfers; use explicit rests where independently reviewed voice is silent. Do not invent a tie to shorten or split the written note."
            p.put_artifact(local['image']);agreed=None
            for model in (SOL,ASTRA):
                localpasses=[]
                for k in (1,2):
                    pass_id=f"system:{index}:poly:{lane}:{run[0]}-{run[-1]}:{'sol' if model==SOL else 'astra'}:{k}"
                    r,h=reader.read(local['spec'],local['image'],model,pass_id,local['prompt'],SCHEMA);localpasses.append(r);hashes.append(h)
                if all(x['valid'] for x in localpasses):
                    left,right=(equivalent_notation(x['normalized']) for x in localpasses)
                    if left==right:agreed=left;break
            if agreed is None:return None,hashes
            for b in agreed['bars']:
                for l in b['lanes']:
                    key=(b['bar'],l['lane'])
                    if key in grid and grid[key]!=l['events']:return None,hashes
                    grid[key]=l['events']
        missing={n for n in numbers if (n,lane) not in grid}
        if missing and bands is None:return None,hashes
        for run in contiguous(numbers,missing):
            local=make_local(spec,raw,bands,lane,run);localpasses=[]
            p.put_artifact(local['image'])
            for k in (1,2):
                pass_id=f'system:{index}:lane:{lane}:{run[0]}-{run[-1]}:astra:{k}'
                r,h=reader.read(local['spec'],local['image'],ASTRA,pass_id,local['prompt'],SCHEMA);localpasses.append(r);hashes.append(h)
            agreed=consensus(local['spec'],localpasses)
            if agreed is None and all(x['valid'] for x in localpasses):
                left,right=(equivalent_notation(x['normalized']) for x in localpasses)
                if left==right:agreed=left
            if agreed is None:return None,hashes
            for b in agreed['bars']:grid[(b['bar'],lane)]=b['lanes'][0]['events']
    require(len(grid)==len(numbers)*len(result_spec['lanes']),'Missing normalized lane/bar cells')
    candidate={'bars':[{'bar':b,'lanes':[{'lane':l,'events':grid[(b,l)]} for l in result_spec['lanes']]} for b in numbers],'issues':[]}
    try:return norm(result_spec,candidate),hashes
    except (InvalidDraft,ValueError,TypeError,KeyError):return None,hashes

def receive_notation_correction(p,claim,layout):
    p.db.execute("CREATE TABLE IF NOT EXISTS notation_corrections(job TEXT NOT NULL,crop_sha TEXT NOT NULL,correction_sha TEXT NOT NULL,PRIMARY KEY(job,crop_sha))")
    h=claim.get('correction_sha')
    if not h:return
    outer=json.loads(p.artifact(h).read_text());issue=p.db.execute('SELECT * FROM review_outbox WHERE id=?',(outer['issue_id'],)).fetchone()
    require(issue is not None and issue['job']==claim['job'] and issue['stage']=='transcribe' and issue['status']=='resolved' and issue['correction_sha']==h,'Correction not an exact resolved review')
    item=json.loads(p.artifact(outer['artifact_sha']).read_text())
    if item.get('format')=='ueben-polyphony-scope-2':
        evidence=json.loads(p.artifact(issue['evidence_sha']).read_text())
        require(item['crop_sha'] in evidence['artifacts'],'Extended independent scope not tied to hold')
        validate_polyphony_plan(layout,item)
        old=p.db.execute('SELECT scope_sha FROM notation_polyphony WHERE job=?',(claim['job'],)).fetchone()
        require(old is not None and old['scope_sha'] in (item['previous_scope_sha'],outer['artifact_sha']),'Scope extension does not bind exact previous scope')
        previous=json.loads(p.artifact(item['previous_scope_sha']).read_text())
        count=len(previous['lanes']);require(item['lanes'][:count]==previous['lanes'] and len(item['lanes'])>count,'Scope extension changes prior source assignments')
        anchor=next(c for c in layout['chunks'] if c['crop_sha']==item['crop_sha'])
        first=anchor['spec']['bars'][0]['bar']
        require(all(min(l['bars'])>=first for l in item['lanes'][count:]),'Scope extension affects previously paid systems')
        new=polyphony_layout(p,claim['job'],layout,outer['artifact_sha'])
        target=next(c for c in new['chunks'] if c['crop_sha']==item['crop_sha'])
        require(norm(target['spec'],item['draft'])==item['draft'],'Extended crop correction differs')
        with tx(p.db):
            p.db.execute('UPDATE notation_polyphony SET scope_sha=?,correction_sha=? WHERE job=?',(outer['artifact_sha'],h,claim['job']))
            prior=p.db.execute('SELECT correction_sha FROM notation_corrections WHERE job=? AND crop_sha=?',(claim['job'],item['crop_sha'])).fetchone()
            require(prior is None or prior['correction_sha']==h,'Conflicting correction requires reconciliation')
            p.db.execute('INSERT OR IGNORE INTO notation_corrections VALUES(?,?,?)',(claim['job'],item['crop_sha'],h))
        return
    if item.get('format')=='ueben-polyphony-scope-1':
        evidence=json.loads(p.artifact(issue['evidence_sha']).read_text())
        require(item['crop_sha'] in evidence['artifacts'],'Independent voice scope not tied to hold')
        validate_polyphony_plan(layout,item)
        with tx(p.db):
            old=p.db.execute('SELECT scope_sha FROM notation_polyphony WHERE job=?',(claim['job'],)).fetchone()
            require(old is None or old['scope_sha']==outer['artifact_sha'],'Different independent voice scope requires reconciliation')
            p.db.execute('INSERT OR IGNORE INTO notation_polyphony VALUES(?,?,?)',(claim['job'],outer['artifact_sha'],h))
        return
    layout=polyphony_layout(p,claim['job'],layout)
    if item.get('format')=='ueben-notation-boundary-corrections-1':
        evidence=json.loads(p.artifact(issue['evidence_sha']).read_text())
        require(evidence['reason']=='Cross-system tie continuity unresolved; inspect exact adjacent source passages','Boundary correction requires exact tie review')
        require(set(item)=={'format','source_sha','layout_sha','scope_sha','readings','method'} and item['source_sha']==layout['source_sha'] and item['layout_sha']==digest(layout) and item['method']=='independent-visual-source-review','Boundary correction scope differs')
        require(item['scope_sha'] in evidence['artifacts'],'Boundary review scope not in evidence')
        scope=json.loads(p.artifact(item['scope_sha']).read_text());require(scope['format']=='ueben-notation-boundary-review-1' and scope['layout_sha']==digest(layout),'Wrong boundary review')
        allowed={x for c in scope['conflicts'] for x in (c['left_crop'],c['right_crop']) if x is not None};chunks={c['crop_sha']:c for c in layout['chunks']}
        require(isinstance(item['readings'],list) and 1<=len(item['readings'])<=len(allowed),'No exact boundary readings')
        seen=set()
        p.db.execute('CREATE TABLE IF NOT EXISTS notation_correction_history(job TEXT NOT NULL,crop_sha TEXT NOT NULL,old_sha TEXT NOT NULL,new_sha TEXT NOT NULL,PRIMARY KEY(job,crop_sha,new_sha))')
        with tx(p.db):
            for r in item['readings']:
                require(set(r)=={'crop_sha','draft','supersedes'} and r['crop_sha'] in allowed and r['crop_sha'] in chunks and r['crop_sha'] not in seen,'Boundary correction outside reviewed passages')
                crop=r['crop_sha'];seen.add(crop)
                require(norm(chunks[crop]['spec'],r['draft'])==r['draft'],'Boundary draft differs from normalized scope')
                previous=p.db.execute('SELECT correction_sha FROM notation_corrections WHERE job=? AND crop_sha=?',(claim['job'],crop)).fetchone()
                prior=previous['correction_sha'] if previous else None
                require(prior==r['supersedes'] or prior==h,'Boundary correction does not expressly supersede the exact prior review')
                if prior==h:continue
                if prior:
                    p.db.execute('INSERT INTO notation_correction_history VALUES(?,?,?,?)',(claim['job'],crop,prior,h))
                    p.db.execute('UPDATE notation_corrections SET correction_sha=? WHERE job=? AND crop_sha=?',(h,claim['job'],crop))
                else:p.db.execute('INSERT INTO notation_corrections VALUES(?,?,?)',(claim['job'],crop,h))
        return
    if item.get('format')=='ueben-notation-corrections-1':
        # A budget review may contain multiple exact source systems, not a
        # fresh API call. Only the authenticated unresolved suffix is writable.
        evidence=json.loads(p.artifact(issue['evidence_sha']).read_text())
        require(evidence['reason'].startswith('Authorized API budget reached before generation;'),'Batch correction requires budget review')
        require(set(item)=={'format','source_sha','layout_sha','scope_sha','readings','method'} and item['source_sha']==layout['source_sha'] and item['layout_sha']==digest(layout) and item['method']=='independent-visual-source-review','Batch correction source or method differs')
        require(item['scope_sha'] in evidence['artifacts'],'Batch correction scope not in evidence')
        scope=json.loads(p.artifact(item['scope_sha']).read_text())
        require(scope.get('format')=='ueben-notation-budget-review-1' and scope.get('layout_sha')==digest(layout) and scope.get('source_sha')==layout['source_sha'],'Batch review scope differs')
        allowed=set(scope['reviewable_crop_shas']);chunks={c['crop_sha']:c for c in layout['chunks']}
        require(isinstance(item['readings'],list) and 1<=len(item['readings'])<=len(allowed),'Batch review has no valid readings')
        seen=set()
        for reading in item['readings']:
            require(isinstance(reading,dict) and set(reading)=={'crop_sha','draft'} and reading['crop_sha'] in allowed and reading['crop_sha'] in chunks and reading['crop_sha'] not in seen,'Batch reading outside exact unresolved source scope')
            crop=reading['crop_sha'];seen.add(crop)
            require(norm(chunks[crop]['spec'],reading['draft'])==reading['draft'],'Batch crop reading is not normalized')
        require(scope['reviewable_crop_shas'][0] in seen,'Batch must resolve the currently held crop')
        with tx(p.db):
            for crop in seen:
                previous=p.db.execute('SELECT correction_sha FROM notation_corrections WHERE job=? AND crop_sha=?',(claim['job'],crop)).fetchone()
                require(previous is None or previous['correction_sha']==h,'Conflicting correction requires reconciliation')
                p.db.execute('INSERT OR IGNORE INTO notation_corrections VALUES(?,?,?)',(claim['job'],crop,h))
        return
    require(set(item)=={'format','source_sha','crop_sha','draft','method'} and item['format']=='ueben-notation-correction-1' and item['source_sha']==layout['source_sha'] and item['method']=='independent-visual-source-review','Missing exact notation correction')
    evidence=json.loads(p.artifact(issue['evidence_sha']).read_text());require(item['crop_sha'] in evidence['artifacts'],'Correction not in reviewed evidence')
    chunk=next((x for x in layout['chunks'] if x['crop_sha']==item['crop_sha']),None);require(chunk is not None,'Correction crop does not exist in source layout')
    require(norm(chunk['spec'],item['draft'])==item['draft'],'Correction not structurally normalized')
    with tx(p.db):
        previous=p.db.execute('SELECT correction_sha FROM notation_corrections WHERE job=? AND crop_sha=?',(claim['job'],item['crop_sha'])).fetchone();require(previous is None or previous['correction_sha']==h,'Conflicting correction requires reconciliation')
        p.db.execute('INSERT OR IGNORE INTO notation_corrections VALUES(?,?,?)',(claim['job'],item['crop_sha'],h))

def retained_correction(p,claim,chunk,*,base=None,plan=None):
    row=p.db.execute('SELECT correction_sha FROM notation_corrections WHERE job=? AND crop_sha=?',(claim['job'],chunk['crop_sha'])).fetchone()
    if not row:return None,None
    outer=json.loads(p.artifact(row['correction_sha']).read_text());item=json.loads(p.artifact(outer['artifact_sha']).read_text())
    if item.get('format') in ('ueben-notation-corrections-1','ueben-notation-boundary-corrections-1'):
        result=next(x['draft'] for x in item['readings'] if x['crop_sha']==chunk['crop_sha'])
    else:result=item['draft']
    if base is not None:result=append_reviewed_silence(p,result,chunk,base,plan)
    else:require(norm(chunk['spec'],result)==result,'Retained correction differs')
    return result,row['correction_sha']

def boundary_conflicts(records):
    """Report exact lane and pair of source crops, never guess a missing tie."""
    prior={};last_crop=None;out=[]
    for rec in records:
        crop=rec['spec']['crop_sha256'];v=rec['agreed']
        for first,last in zip(v['bars'][0]['lanes'],v['bars'][-1]['lanes']):
            lane=first['lane'];require(lane==last['lane'],'Inconsistent exact lane order')
            entering=sorted(first['events'][0]['te']);leaving=prior.get(lane,[])
            if entering!=leaving:out.append({'lane':lane,'left_crop':last_crop,'right_crop':crop,'outgoing':leaving,'incoming':entering})
            prior[lane]=sorted(last['events'][-1]['ts'])
        last_crop=crop
    for lane,leaving in prior.items():
        if leaving:out.append({'lane':lane,'left_crop':last_crop,'right_crop':None,'outgoing':leaving,'incoming':[]})
    return out

def do_transcribe(p,claim,provider):
    require(claim['stage']=='transcribe','Wrong transcription claim');base=dependency(p,claim['job'],'layout');require(base['format']=='ueben-pipeline-layout-1','Wrong layout stage receipt');reader=PassReader(p,claim,provider);records=[]
    polyphony_layout(p,claim['job'],base) # initialize durable scope table
    receive_notation_correction(p,claim,base)
    layout=polyphony_layout(p,claim['job'],base)
    plan=json.loads(p.artifact(layout['polyphony_scope_sha']).read_text()) if 'polyphony_scope_sha' in layout else None
    # New scores can identify independent trouble spots before spending on
    # localized retries. Existing corrections/expanded scopes and no-paid
    # continuation retain their exact prior processing order.
    scan=[]
    if provider is not None and plan is None and not p.db.execute('SELECT 1 FROM notation_corrections WHERE job=?',(claim['job'],)).fetchone():
        scan=preacquire_system_pairs(reader,base)
    for i,(original,chunk) in enumerate(zip(base['chunks'],layout['chunks']),1):
        corrected,review_sha=retained_correction(p,claim,chunk,base=original,plan=plan)
        try:
            if corrected is None:
                historic,historic_plan=historical_scope(p,claim['job'],base,layout,i-1)
                result,h=localized_chunk(reader,original,i,expanded=historic['chunks'][i-1],plan=historic_plan)
                if result is not None:result=append_reviewed_silence(p,result,chunk,original,plan)
            else:result,h=corrected,[review_sha]
        except ProviderBudgetStop:
            # Generation never submitted for this pass. Prior exact responses
            # remain retained and a source reviewer can complete this crop.
            h=[r['artifact_sha'] for r in p.db.execute("SELECT artifact_sha FROM notation_passes WHERE job=? AND stage=? AND pass_id LIKE ?",(claim['job'],claim['stage'],f'system:{i}:%'))]
            scope=p.put_artifact(encoded({'format':'ueben-notation-review-scope-1','spec':chunk['spec'],'base_spec':original['spec'],'polyphony_scope_sha':layout.get('polyphony_scope_sha')}))
            layout_sha=p.put_artifact(encoded(layout))
            # The full source/layout and exact already-completed prefix allow
            # independent review of the unresolved suffix without more API
            # calls or one expensive machine boot per individual crop.
            suffix=[x['crop_sha'] for x in layout['chunks'][i-1:]]
            prefix=p.put_artifact(encoded({'format':'ueben-review-prefix-1','layout_sha':layout_sha,'records':records}))
            budget_scope=p.put_artifact(encoded({'format':'ueben-notation-budget-review-1','layout_sha':layout_sha,'source_sha':layout['source_sha'],'reviewable_crop_shas':suffix,'prefix_sha':prefix}))
            objects=[chunk['crop_sha'],scope,*h,layout_sha,budget_scope,prefix,*scan]
            # Bound exact raw evidence conservatively for base64 transport.
            used=sum(p.artifact(x).stat().st_size for x in set(objects))
            known=p.artifact(layout['source_sha']).stat().st_size
            if known+used<=5*1024*1024:objects.append(layout['source_sha'])
            else:
                for x in suffix[1:]:
                    n=p.artifact(x).stat().st_size
                    if used+n>5*1024*1024:break
                    objects.append(x);used+=n
            return hold(p,claim,'Authorized API budget reached before generation; review exact source crop without increasing spend',objects)
        if result is None:
            scope=p.put_artifact(encoded({'format':'ueben-notation-review-scope-1','spec':chunk['spec'],'base_spec':original['spec'],'polyphony_scope_sha':layout.get('polyphony_scope_sha')}))
            objects=[chunk['crop_sha'],scope,*h,*scan]
            # If independently timed voices were discovered, the reviewer
            # needs the *whole source scope* to map entries and exits in one
            # pass. Do not send only a single bar and repeatedly discover the
            # same missing voice. Raw model assertions cannot assign a lane.
            reports=[json.loads(p.artifact(x).read_text()) for x in scan]
            detected=[g for r in reports if r['crop_sha']==chunk['crop_sha'] for g in r['gaps'] if 'independent-voice' in g['kinds']]
            if not detected:
                for x in h:
                    r=json.loads(p.artifact(x).read_text())
                    if isinstance(r,dict):
                        detected.extend({'bar':n,'lane':l,'kinds':['independent-voice'],'next':'source-scope-review'} for n,l in sorted(reported_polyphony(r)) if l in original['spec']['lanes'] and n in {b['bar'] for b in original['spec']['bars']})
            if detected:
                layout_sha=p.put_artifact(encoded(base))
                diagnostic=p.put_artifact(encoded({'format':'ueben-independent-voice-scope-request-1','source_sha':base['source_sha'],'layout_sha':layout_sha,'anchor_crop_sha':chunk['crop_sha'],'affected_cells':detected,'all_system_crop_shas':[c['crop_sha'] for c in base['chunks']],'previous_scope_sha':layout.get('polyphony_scope_sha')}))
                objects.extend([layout_sha,diagnostic]);size=sum(p.artifact(x).stat().st_size for x in set(objects))
                # Prefer the exact original PDF over dozens of crop images;
                # if it is too large, include as many exact crops as fit.
                candidates=[base['source_sha'],*[c['crop_sha'] for c in base['chunks'] if c['crop_sha']!=chunk['crop_sha']]]
                for x in candidates:
                    n=p.artifact(x).stat().st_size
                    if size+n<=5*1024*1024:
                        objects.append(x);size+=n
                        if x==base['source_sha']:break
            return hold(p,claim,'Unresolved localized notation; inspect exact source crop and independent readings',objects)
        records.append({'spec':chunk['spec'],'agreed':result,'pass_hashes':h,'correction_sha':review_sha})
    if not full_tie_consensus(records):
        conflicts=boundary_conflicts(records);require(conflicts,'Unexplained tie continuity discrepancy')
        scope=p.put_artifact(encoded({'format':'ueben-notation-boundary-review-1','layout_sha':digest(layout),'conflicts':conflicts,'records':records}))
        layout_sha=p.put_artifact(encoded(layout));objects=[scope,layout_sha]
        # Include exact adjacent system images, original PDF when small, and
        # prior correction identities in the records. Bound transport bytes.
        candidates=[layout['source_sha'],*dict.fromkeys(x for c in conflicts for x in (c['left_crop'],c['right_crop']) if x)]
        size=sum(p.artifact(h).stat().st_size for h in objects)
        for h in candidates:
            n=p.artifact(h).stat().st_size
            if size+n<=5*1024*1024:objects.append(h);size+=n
        return hold(p,claim,'Cross-system tie continuity unresolved; inspect exact adjacent source passages',objects)
    artifact=p.put_artifact(encoded({'format':'ueben-pipeline-transcription-draft-1','source_sha':layout['source_sha'],'layout_sha':digest(layout),'chunks':records,'score_verified':False}))
    receipt(p,claim,artifact);return None

def receive_layout_page_correction(p,claim,item,outer,row):
    from gpt_layout import validate_proposal
    require(set(item)=={'format','source_sha','scope_sha','page','crop_sha','geometry','method'} and item['method']=='independent-visual-source-review','Invalid page-local correction')
    require(type(item['page']) is int and item['page']>=1 and ishash(item['scope_sha']),'Invalid corrected page')
    _,source=source_manifest(p,claim['job'])
    require(item['source_sha']==source['source_sha'],'Page correction source differs')
    scope=json.loads(p.artifact(item['scope_sha']).read_text())
    require(scope['format']=='ueben-layout-input-1' and scope['scope']['source_sha256']==source['source_sha'],'Page correction original scope differs')
    evidence=json.loads(p.artifact(row['evidence_sha']).read_text())
    require(item['crop_sha'] in evidence['artifacts'],'Page correction outside exact review crop')
    pass_ids={f"layout:page:{item['page']}:sol:{k}" for k in (1,2)}
    observed={r['pass_id'] for r in p.db.execute('SELECT pass_id,artifact_sha FROM notation_passes WHERE job=? AND stage=?',(claim['job'],'layout')) if r['artifact_sha'] in evidence['artifacts']}
    require(observed==pass_ids,'Page correction does not match both original readings')
    validate_proposal({'systems':item['geometry'],'issues':[]})
    p.db.execute('CREATE TABLE IF NOT EXISTS layout_page_corrections(job TEXT NOT NULL,page INTEGER NOT NULL,scope_sha TEXT NOT NULL,crop_sha TEXT NOT NULL,artifact_sha TEXT NOT NULL,PRIMARY KEY(job,page))')
    with tx(p.db):
        old=p.db.execute('SELECT * FROM layout_page_corrections WHERE job=? AND page=?',(claim['job'],item['page'])).fetchone()
        require(old is None or old['artifact_sha']==outer['artifact_sha'],'Different retained page correction')
        p.db.execute('INSERT OR IGNORE INTO layout_page_corrections VALUES(?,?,?,?,?)',(claim['job'],item['page'],item['scope_sha'],item['crop_sha'],outer['artifact_sha']))
    return item['scope_sha']

def do_layout_propose(p,claim,scope_sha,provider):
    """Independent per-page geometry from a source-bound metadata scope.

    The scope includes explicitly supported meter/lane/tempo/dynamics metadata
    (from an exact verified prior source or independent visual examination).
    Page readings determine actual systems and durations. Agreeing, complete
    proposals progress without a blanket sign-off; failed pages go to Dot.
    """
    from gpt_layout import validate_scope,validate_page_spec,validate_proposal,merge,PROMPT as LP,PAGE_SCHEMA
    from gpt_score import raster_page
    require(claim['stage']=='layout','Wrong layout claim');p.owned(claim['job'],'layout',claim['token']);_,source=source_manifest(p,claim['job']);q=json.loads(p.artifact(scope_sha).read_text());require(set(q)=={'format','scope','marks','scope_evidence_sha'} and q['format']=='ueben-layout-input-1','Missing source metadata scope')
    s=validate_scope(q['scope']);require(s['source_sha256']==source['source_sha'],'Scope source differs')
    proof=json.loads(p.artifact(q['scope_evidence_sha']).read_text());require(proof=={'format':'ueben-layout-input-evidence-1','source_sha':source['source_sha'],'scope_sha':digest(s),'marks_sha':digest(q['marks']),'method':'verified-existing-source-or-independent-visual-review'},'Source metadata evidence differs')
    p.db.execute('CREATE TABLE IF NOT EXISTS layout_page_corrections(job TEXT NOT NULL,page INTEGER NOT NULL,scope_sha TEXT NOT NULL,crop_sha TEXT NOT NULL,artifact_sha TEXT NOT NULL,PRIMARY KEY(job,page))')
    reader=PassReader(p,claim,provider);n=inspect_pdf(p.artifact(source['source_sha']));bar=s['first_bar'];meter=None;chunks=[];bars=[];roles=[];page_receipts=[]
    with tempfile.TemporaryDirectory(dir=p.root) as d:
        for i in range(1,n+1):
            target=Path(d)/f'{i:04d}.png';raster_page(p.artifact(source['source_sha']),i,target);raw=target.read_bytes();h=p.put_artifact(raw)
            spec=validate_page_spec({'format':'ueben-layout-page-1','source_sha256':source['source_sha'],'crop_sha256':h,'page':i,'lanes':[l['lane'] for l in s['lanes']],'previous_meter':meter,'render_permission_confirmed':True});passes=[];ph=[]
            corrected=p.db.execute('SELECT * FROM layout_page_corrections WHERE job=? AND page=?',(claim['job'],i)).fetchone()
            if corrected:
                require(corrected['scope_sha']==scope_sha and corrected['crop_sha']==h,'Corrected page source or scope changed')
                item=json.loads(p.artifact(corrected['artifact_sha']).read_text());geometry=validate_proposal({'systems':item['geometry'],'issues':[]})
                ph.append(corrected['artifact_sha'])
            else:
                for k in (1,2):
                    # Retain exact original prompt for existing paid passes;
                    # clarify issues for new pages without replaying old ones.
                    ident=f'layout:page:{i}:sol:{k}'
                    existing=p.db.execute('SELECT scope_sha FROM notation_passes WHERE job=? AND stage=? AND pass_id=?',(claim['job'],'layout',ident)).fetchone()
                    prior_prompt=existing is not None and existing['scope_sha']==digest({'model':SOL,'spec':spec,'prompt':LP,'schema':PAGE_SCHEMA,'layout':True,'staff':False})
                    if existing is None and provider is not None:
                        # Old reservation may exist without a notation_pass row
                        # after interruption. Recovery refuses ambiguous replay.
                        prior_prompt=provider.recover_pass(SOL,LP,spec,raw,PAGE_SCHEMA,ident,layout=True) is not None
                    prompt=LP if prior_prompt else LP+"\nOnly put genuinely unresolved geometry, meter, bar counting or scope in issues. Informational observations, normal carried meter, a pickup with known duration, and clear performance instructions are not unresolved layout issues; return issues=[] when geometry is complete."
                    v,phash=reader.read(spec,raw,SOL,ident,prompt,PAGE_SCHEMA,layout=True);passes.append(v);ph.append(phash)
                geometry=merge(passes[0]['normalized'],passes[1]['normalized']) if all(v['valid'] for v in passes) else None
                if geometry is None:return hold(p,claim,'Independent page geometry disagrees; inspect this page',[h,scope_sha,*ph])
            roles.append('music' if geometry else 'nonmusic');page_receipts.extend(ph)
            for system in geometry:
                ids=[]
                for b in system['bars']:
                    if b['printed_bar'] not in (None,bar):return hold(p,claim,'Printed bar label differs from continuous interpretation',[h,*ph])
                    ids.append(bar);bars.append({'bar':bar,**{k:v for k,v in b.items() if k!='printed_bar'}});meter=[b['beats'],b['beat_type']];bar+=1
                chunks.append({'page':i,'bbox':system['bbox'],'bars':ids})
    manifest={'format':'ueben-gpt-score-1','source_sha256':source['source_sha'],'source_reviewed_for_transcription':True,'render_permission_confirmed':True,'source_scope_complete':True,'title':s['title'],'composer':s['composer'],'bpm':s['bpm'],'lanes':s['lanes'],'ignored_source_lanes':s['ignored_source_lanes'],'bars':bars,'chunks':chunks,'marks':q['marks']}
    try:validate_manifest(manifest)
    except (InvalidDraft,ValueError,TypeError,KeyError):return hold(p,claim,'Source marks or measure scope conflict with independent layout',[scope_sha,*page_receipts])
    # Record actual independent page receipts separately; no inference of staff
    # bands. If a reading disagrees later, obtain reviewed geometry or Dot review.
    bands=[None]*len(chunks);evidence=p.put_artifact(encoded({'format':'ueben-layout-evidence-1','source_sha':source['source_sha'],'manifest_sha':digest(manifest),'page_roles_sha':digest(roles),'staff_bands_sha':digest(bands),'method':'verified-existing-source-or-independent-visual-review'}));reviewed=p.put_artifact(encoded({'format':'ueben-layout-reviewed-1','source_sha':source['source_sha'],'manifest':manifest,'page_roles':roles,'staff_bands':bands,'scope_evidence_sha':evidence}));return do_layout_from_manifest(p,claim,reviewed)

def do_layout(p,claim,scope_sha,provider=None):
    """Route fresh/existing layout and exact Dot correction, never infer scope."""
    if claim.get('correction_sha'):
        outer=json.loads(p.artifact(claim['correction_sha']).read_text());row=p.db.execute('SELECT * FROM review_outbox WHERE id=?',(outer['issue_id'],)).fetchone()
        require(row is not None and row['job']==claim['job'] and row['stage']=='layout' and row['status']=='resolved' and row['correction_sha']==claim['correction_sha'],'Layout correction scope differs');scope_sha=outer['artifact_sha']
    scope=json.loads(p.artifact(scope_sha).read_text());kind=scope.get('format')
    if kind=='ueben-layout-review-bundle-1':
        require(claim.get('correction_sha') and set(scope)=={'format','scope','evidence'},'Invalid layout review bundle')
        value=scope['scope'];evidence=scope['evidence']
        require(isinstance(value,dict) and isinstance(evidence,dict) and value.get('format') in ('ueben-layout-reviewed-1','ueben-layout-input-1'),'Invalid layout bundle scope')
        require(value.get('scope_evidence_sha')==sha(encoded(evidence)),'Layout evidence digest differs')
        p.put_artifact(encoded(evidence));scope_sha=p.put_artifact(encoded(value));kind=value['format']
    if kind=='ueben-layout-page-correction-1':
        require(claim.get('correction_sha'),'Page correction must come from a resolved review')
        scope_sha=receive_layout_page_correction(p,claim,scope,outer,row);kind='ueben-layout-input-1'
    if kind=='ueben-layout-reviewed-1':return do_layout_from_manifest(p,claim,scope_sha)
    if kind=='ueben-layout-input-1':return do_layout_propose(p,claim,scope_sha,provider)
    raise ValueError('Unsupported layout evidence')

def do_verify(p,claim,reference_sha):
    """Verify against separate source-bound readings, not model agreement alone.

    Reference is produced by trusted exact-edition reuse or independent visual
    examination of the authorized source. Reference readings are normalized
    again on exact original crop scopes and compared measure by measure.
    """
    require(claim['stage']=='verify','Wrong verification claim');p.owned(claim['job'],'verify',claim['token']);layout=polyphony_layout(p,claim['job']);draft=dependency(p,claim['job'],'transcribe')
    require(draft['format']=='ueben-pipeline-transcription-draft-1' and draft['source_sha']==layout['source_sha'] and draft['layout_sha']==digest(layout),'Draft source or reviewed layout differs')
    p.db.execute("CREATE TABLE IF NOT EXISTS verification_corrections(job TEXT NOT NULL,crop_sha TEXT NOT NULL,correction_sha TEXT NOT NULL,PRIMARY KEY(job,crop_sha))")
    if claim.get('correction_sha'):
        outer=json.loads(p.artifact(claim['correction_sha']).read_text());row=p.db.execute('SELECT * FROM review_outbox WHERE id=?',(outer['issue_id'],)).fetchone();require(row is not None and row['job']==claim['job'] and row['stage']=='verify' and row['status']=='resolved' and row['correction_sha']==claim['correction_sha'],'Verification correction scope differs')
        item=json.loads(p.artifact(outer['artifact_sha']).read_text());require(set(item)=={'format','source_sha','crop_sha','draft','method','reference_sha'} and item['format']=='ueben-verify-correction-1' and item['source_sha']==layout['source_sha'] and item['reference_sha']==reference_sha and item['method']=='independent-visual-source-review','Correction not tied to original independent reference')
        evidence=json.loads(p.artifact(row['evidence_sha']).read_text());require(item['crop_sha'] in evidence['artifacts'],'Wrong correction crop evidence');scope_match=False
        for evidence_hash in evidence['artifacts']:
            if evidence_hash==item['crop_sha']:continue
            try: proposal=json.loads(p.artifact(evidence_hash).read_text())
            except (ValueError,UnicodeDecodeError):continue
            if isinstance(proposal,dict) and proposal.get('format')=='ueben-verification-reference-slice-1' and proposal.get('reference_sha')==reference_sha and proposal.get('crop_sha')==item['crop_sha']:scope_match=True
        require(scope_match,'Wrong independent reference evidence');loc=next((x for x in layout['chunks'] if x['crop_sha']==item['crop_sha']),None);require(loc is not None and norm(loc['spec'],item['draft'])==item['draft'],'Correction shape or source differs')
        with tx(p.db):
            prev=p.db.execute('SELECT correction_sha FROM verification_corrections WHERE job=? AND crop_sha=?',(claim['job'],item['crop_sha'])).fetchone();require(prev is None or prev['correction_sha']==claim['correction_sha'],'Different verification correction');p.db.execute('INSERT OR IGNORE INTO verification_corrections VALUES(?,?,?)',(claim['job'],item['crop_sha'],claim['correction_sha']))
    ref=json.loads(p.artifact(reference_sha).read_text());require(set(ref)=={'format','source_sha','layout_sha','method','readings'} and ref['format']=='ueben-independent-notation-reference-1' and ref['source_sha']==layout['source_sha'] and ref['layout_sha']==digest(layout) and ref['method'] in ('verified-exact-edition','independent-visual-source-review'),'Independent source evidence required')
    require(isinstance(ref['readings'],list) and len(ref['readings'])==len(draft['chunks'])==len(layout['chunks']),'Reference coverage differs')
    merged=[]
    for i,(r,c,l) in enumerate(zip(ref['readings'],draft['chunks'],layout['chunks']),1):
        require(set(r)=={'spec','draft'} and r['spec']==c['spec']==l['spec'],'Independent reference crop scope differs');p.artifact(l['crop_sha'])
        slice_sha=p.put_artifact(encoded({'format':'ueben-verification-reference-slice-1','reference_sha':reference_sha,'crop_sha':l['crop_sha'],'reading':r}))
        try: normalized=norm(r['spec'],r['draft'])
        except (InvalidDraft,ValueError,TypeError,KeyError):return hold(p,claim,'Independent reference contains unresolved source notation',[l['crop_sha'],slice_sha,*c['pass_hashes']])
        candidate=c['agreed'];correction=p.db.execute('SELECT correction_sha FROM verification_corrections WHERE job=? AND crop_sha=?',(claim['job'],l['crop_sha'])).fetchone()
        if correction:
            outer=json.loads(p.artifact(correction['correction_sha']).read_text());item=json.loads(p.artifact(outer['artifact_sha']).read_text());require(item['reference_sha']==reference_sha,'Retained correction used different reference');candidate=norm(l['spec'],item['draft'])
        if equivalent_notation(normalized)!=equivalent_notation(candidate):return hold(p,claim,'Independent visual reference differs from candidate system',[l['crop_sha'],slice_sha,*c['pass_hashes']])
        merged.append({'spec':l['spec'],'agreed':normalized})
    require(full_tie_consensus(merged),'Reference has unresolved cross-system ties')
    artifact=p.put_artifact(encoded({'format':'ueben-pipeline-verified-notation-1','source_sha':layout['source_sha'],'layout_sha':digest(layout),'reference_sha':reference_sha,'chunks':merged,'score_verified':True}));receipt(p,claim,artifact);return None

def do_reuse_verified(p,claim,source_review_sha):
    """Reuse an existing exact-edition, independently verified transcription.

    The private importer supplies the exact source-bound prior review and its
    separate comparison evidence. No paid model calls; retain the ordinary
    independent verify stage (which compares to that separate reference).
    This is not a fallback for scores without an existing verification record.
    """
    require(claim['stage']=='transcribe','Wrong transcription reuse claim');p.owned(claim['job'],'transcribe',claim['token'])
    layout=dependency(p,claim['job'],'layout');r=json.loads(p.artifact(source_review_sha).read_text())
    require(set(r)=={'format','source_sha','layout_sha','method','transcription_sha','reference_sha','prior_acceptance_sha'} and r['format']=='ueben-existing-verified-transcription-1' and r['source_sha']==layout['source_sha'] and r['layout_sha']==digest(layout) and r['method']=='authorized-exact-edition-reuse' and r['transcription_sha']!=r['reference_sha'],'Existing transcription reuse scope differs')
    acceptance=json.loads(p.artifact(r['prior_acceptance_sha']).read_text())
    require(acceptance=={'format':'ueben-existing-score-acceptance-1','source_sha':r['source_sha'],'layout_sha':r['layout_sha'],'transcription_sha':r['transcription_sha'],'reference_sha':r['reference_sha'],'method':'previous-independent-source-verification','result':'verified'},'Prior exact score acceptance missing')
    draft=json.loads(p.artifact(r['transcription_sha']).read_text());ref=json.loads(p.artifact(r['reference_sha']).read_text())
    require(draft.get('format')=='ueben-existing-notation-1' and ref.get('format')=='ueben-independent-notation-reference-1' and all(v.get('source_sha')==r['source_sha'] and v.get('layout_sha')==r['layout_sha'] for v in (draft,ref)),'Prior evidence differs')
    require(len(draft['readings'])==len(ref['readings'])==len(layout['chunks']),'Prior verification coverage differs')
    records=[]
    for d,v,c in zip(draft['readings'],ref['readings'],layout['chunks']):
        require(d['spec']==v['spec']==c['spec'],'Prior exact crop differs');p.artifact(c['crop_sha'])
        a=norm(c['spec'],d['draft']);b=norm(c['spec'],v['draft']);require(a==b,'Prior acceptance is inconsistent with independent reference')
        records.append({'spec':c['spec'],'agreed':a,'pass_hashes':[r['transcription_sha'],r['prior_acceptance_sha']],'correction_sha':None})
    require(full_tie_consensus(records),'Prior notation has unresolved ties')
    artifact=p.put_artifact(encoded({'format':'ueben-pipeline-transcription-draft-1','source_sha':layout['source_sha'],'layout_sha':digest(layout),'chunks':records,'score_verified':False,'reused_review_sha':source_review_sha,'reference_sha':r['reference_sha'],'new_api_calls':0}))
    receipt(p,claim,artifact);return artifact
