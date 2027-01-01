"""Compile verified chord-head notation to explicit voice lanes.

This produces source-bound canonical MusicXML/mapping. It does not by itself
complete the compile stage: exact runtime/phoneme and timeline verification
must follow. No divisi is guessed using pitch ordering or harmony.
"""
import tempfile,json
from fractions import Fraction
from pathlib import Path
from pipeline import require,digest,tx
from pipeline_intake import encoded
from pipeline_notation import dependency,polyphony_layout
from gpt_score import musicxml_and_mapping,validate_manifest
from job_format import PARTS
from score_xml import score

def combine_disjoint_streams(streams):
    """Merge explicit same-voice source streams, preserving every note.

    Different source lanes may feed one approved voice at different times
    (e.g. a lower voice is notated separately only for an independent rhythm).
    No simultaneous notes, unreviewed duplicate or inferred voice is allowed.
    """
    notes=[];lengths=set()
    for events in streams:
        at=Fraction()
        for e in events:
            dur=Fraction(e['quarters_numerator'],e['quarters_denominator']);require(dur>0,'Invalid source duration')
            if e['pitch'] is not None:notes.append((at,at+dur,e))
            at+=dur
        lengths.add(at)
    require(len(lengths)==1,'Merged voice source bars differ in duration')
    total=next(iter(lengths));notes.sort(key=lambda x:x[0]);out=[];cursor=Fraction()
    def rest(d):
        return {'kind':'rest','pitch':None,'quarters_numerator':d.numerator,'quarters_denominator':d.denominator,'lyric':None,'syllabic':None,'tie_start':False,'tie_stop':False,'uncertain':False}
    for a,b,e in notes:
        require(a>=cursor,'Explicit shared render voice has overlapping source notes')
        if a>cursor:out.append(rest(a-cursor))
        out.append(e);cursor=b
    if cursor<total:out.append(rest(total-cursor))
    return out

def canonicalize(layout,verified,split=None,merges=None):
    require(layout['format']=='ueben-pipeline-layout-1' and verified['format']=='ueben-pipeline-verified-notation-1' and verified['score_verified'] is True and verified['source_sha']==layout['source_sha'] and verified['layout_sha']==digest(layout),'Missing verified source notation')
    m=json.loads(json.dumps(layout['manifest']));bars=[b for c in verified['chunks'] for b in c['agreed']['bars']];require([b['bar'] for b in bars]==[b['bar'] for b in m['bars']],'Canonical bar coverage differs')
    original={l['lane']:l for l in m['lanes']};split=split or {};merges=merges or {}
    require(set(split)<=set(original) and isinstance(merges,dict),'Unknown divided source lane or merge')
    voices={};render_lanes=[]
    for lane,l in original.items():
        data=split.get(lane)
        if data is None: voices[lane]=[l];continue
        require(set(data)=={'voices','events'} and isinstance(data['voices'],list) and len(data['voices'])>=2,'Explicit divided voices missing')
        assigned=[]
        for v in data['voices']:
            require(set(v)=={'lane','part','label'} and v['part'] in PARTS,'Invalid explicit divided voice')
            v={**v,'written_to_sounding_octaves':l['written_to_sounding_octaves']};assigned.append(v)
        require(len({v['part'] for v in assigned})==len(assigned),'Duplicate render voice within one source lane')
        voices[lane]=assigned
    by_part={};contributors={}
    for source,vs in voices.items():
        for v in vs:
            prior=by_part.get(v['part'])
            if prior is not None:require(prior==v,'Shared render part descriptors differ')
            else:by_part[v['part']]=v;render_lanes.append(v)
            contributors.setdefault(v['part'],[]).append(source)
    shared={part:sorted(sources) for part,sources in contributors.items() if len(sources)>1}
    require(all(isinstance(v,list) and len(v)==len(set(v)) for v in merges.values()) and shared=={k:sorted(v) for k,v in merges.items()},'Duplicate rendered voice requires exact explicit source merge')
    require(len({x['lane'] for x in render_lanes})==len(render_lanes),'Duplicate rendered lane')
    output=[];seen=set()
    for bar in bars:
        out={l['lane']:{source:[] for source in contributors[l['part']]} for l in render_lanes}
        for lane in bar['lanes']:
            name=lane['lane'];vo=voices[name];data=split.get(name)
            for i,e in enumerate(lane['events']):
                k=f"{bar['bar']}:{i}"
                if data is None:
                    require(len(e['p'])<=1,'Chordal source requires explicit source-bound divisi assignment');assignment=[{'pitch':e['p'][0] if e['p'] else None,'tie_start':bool(e['ts']),'tie_stop':bool(e['te'])}]
                else:
                    require(k in data['events'],'Missing exact divided event');seen.add((name,k));assignment=data['events'][k];require(isinstance(assignment,list) and len(assignment)==len(vo),'Wrong divided lane count')
                    for a in assignment:require(set(a)=={'pitch','tie_start','tie_stop'} and type(a['tie_start']) is bool and type(a['tie_stop']) is bool and a['pitch'] in (None,*e['p']) and (a['pitch'] is not None or not(a['tie_start'] or a['tie_stop'])),'Divided voice adds unsupported note or tie')
                    require({a['pitch'] for a in assignment if a['pitch'] is not None}==set(e['p']) and {a['pitch'] for a in assignment if a['tie_start']}==set(e['ts']) and {a['pitch'] for a in assignment if a['tie_stop']}==set(e['te']),'Divisi assignment omits or changes source pitch or tie')
                for v,a in zip(vo,assignment):
                    pitch=a['pitch'];out[v['lane']][name].append({'kind':'note' if pitch else 'rest','pitch':pitch,'quarters_numerator':e['n'],'quarters_denominator':e['d'],'lyric':e['l'] if pitch else None,'syllabic':e['sy'] if pitch else None,'tie_start':a['tie_start'],'tie_stop':a['tie_stop'],'uncertain':False})
        lines=[]
        for l in render_lanes:
            streams=list(out[l['lane']].values())
            events=streams[0] if len(streams)==1 else combine_disjoint_streams(streams)
            lines.append({'lane':l['lane'],'events':events})
        output.append({'bar':bar['bar'],'lanes':lines})
    require(seen=={(l,k) for l,v in split.items() for k in v['events']},'Extra or missing divided events');m['lanes']=render_lanes;validate_manifest(m)
    xml,mapping=musicxml_and_mapping(m,output)
    # The existing strict MusicXML parser catches cross-measure per-voice ties,
    # exact durations, non-overlap, octave conversion and lane mapping.
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'canonical.musicxml';f.write_bytes(xml);parsed=score(f,mapping)
    return xml,mapping,parsed

def prepare_canonical(p,claim,split_sha=None):
    require(claim['stage']=='compile','Wrong compile stage');p.owned(claim['job'],'compile',claim['token']);layout=polyphony_layout(p,claim['job']);verified=dependency(p,claim['job'],'verify');split=None;merges=None
    if split_sha is not None:
        r=json.loads(p.artifact(split_sha).read_text())
        common={'format','source_sha','verified_sha','assignments','method'}
        require((set(r)==common and r['format']=='ueben-verified-divisi-assignments-1' or set(r)==common|{'merges'} and r['format']=='ueben-verified-divisi-assignments-2') and r['source_sha']==verified['source_sha'] and r['verified_sha']==digest(verified) and r['method']=='independent-visual-source-review','Unverified divided voice assignment')
        split=r['assignments'];merges=r.get('merges')
    xml,mapping,parsed=canonicalize(layout,verified,split,merges);return {'source_sha':verified['source_sha'],'verified_sha':digest(verified),'musicxml_sha':p.put_artifact(xml),'mapping_sha':p.put_artifact(encoded(mapping)),'parsed_sha':p.put_artifact(encoded(parsed)),'split_sha':split_sha}

# Bind the pipeline revision to the exact approved code/configuration. Runtime
# graph bytes are checked separately by the native worker before synthesis.
import hashlib
import score_prepare as prep
from performance_timing import apply_timing,validate_timing
from pipeline_notation import hold,receipt
from pipeline_intake import source_manifest
from job_format import PROFILE,job_id,note_grid

ROOT=Path(__file__).resolve().parent
def native_profile():
    names=['runtime/runtime-manifest.json','runtime/preferences.json','runtime/synthesis-quality.json',
           'runtime/d3_native.py','runtime/native_variance.py','runtime/native_integrity.py',
           'runtime/rest_cleanup.py','native_render.py','render_job.py','repair_job.py','repair_d3.py',
           'native_repair.py','score_prepare.py','job_format.py']
    return {'format':'ueben-native-profile-1','profile':PROFILE,'files':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names}}

def require_profile(p,job):
    profile=native_profile();row=p.db.execute('SELECT profile_sha FROM pipeline_jobs WHERE id=?',(job,)).fetchone()
    require(row is not None and row[0]==digest(profile),'Pipeline revision is not the exact approved native profile')
    return profile

def _reviewed_pronunciations(p,claim,canonical,pron_sha):
    if pron_sha is None:return None,None
    d=json.loads(p.artifact(pron_sha).read_text())
    require(set(d)=={'format','source_sha','canonical_sha','profile_sha','method','pronunciations'} and
            d['format']=='ueben-reviewed-pronunciations-1' and d['source_sha']==canonical['source_sha'] and
            d['canonical_sha']==digest(canonical) and d['profile_sha']==digest(native_profile()) and
            d['method'] in ('verified-existing-exact-phonemes','independent-pronunciation-review') and
            isinstance(d['pronunciations'],dict),'Pronunciation evidence does not bind canonical score and profile')
    return d['pronunciations'],pron_sha

def locked_pronunciation_inventory(models,parsed,canonical,profile):
    """Expose only the actual locked voice token names, not model files."""
    names=sorted({prep.MANIFEST['assignments'][p['part']] for p in parsed['parts']})
    inventories={}
    for name in names:
        phones,langs=prep.inventory(models,name)
        inventories[name]={'tokens':sorted(phones),'languages':sorted(langs)}
    return {'format':'ueben-locked-pronunciation-inventory-1','source_sha':canonical['source_sha'],'canonical_sha':digest(canonical),'profile_sha':digest(profile),'models':inventories}

def pronunciation_issues(parsed,reviewed,inventory):
    """Check exact note scope, model tokens and melisma continuity before native compile."""
    ids={n['id'] for part in parsed['parts'] for n in part['notes']}
    if set(reviewed)!=ids:return [{'note':'score','reason':'note-scope'}]
    issues=[]
    for part in parsed['parts']:
        model=prep.MANIFEST['assignments'][part['part']];inv=inventory['models'][model]
        available=set(inv['tokens']);langs=set(inv['languages'])
        prior=None;end=None
        for n in part['notes']:
            v=reviewed[n['id']];q=Fraction(n['q_start']);dur=Fraction(n['q_duration']);reason=None
            if not isinstance(v,dict) or v.get('confirmed') is not True:reason='unconfirmed'
            elif v.get('continuation_of') is not None:
                if prior is None or v['continuation_of']!=prior or q!=end or v.get('phonemes') or 'durations_frames' in v:reason='continuation'
            else:
                phones=v.get('phonemes');nucleus=v.get('nucleus')
                if not isinstance(phones,list) or not phones or not all(isinstance(x,str) and x in available and x not in ('SP','AP','sp','ap') for x in phones):reason='locked-token'
                elif v.get('language')!='en' or langs and 'en' not in langs or v.get('token_languages',['en']*len(phones))!=['en']*len(phones):reason='language'
                elif 'durations_frames' in v:reason='fixed-duration'
                else:
                    bare=[x.removeprefix('en/') for x in phones];vowels=[i for i,x in enumerate(bare) if x in prep.VOWELS]
                    if type(nucleus) is not int or not (vowels and nucleus==vowels[0] or bare==['m'] and nucleus==0):reason='vowel-nucleus'
                prior=n['id'] if reason is None else None
            if reason:issues.append({'note':n['id'],'reason':reason})
            end=q+dur
    return issues

def _compile_inputs(p,claim,split_sha,pron_sha,timing_sha):
    """Retain separately reviewed split and phoneme inputs across review wakes."""
    j=claim['job']; p.db.execute('CREATE TABLE IF NOT EXISTS acquired_compile_inputs(job TEXT NOT NULL,kind TEXT NOT NULL,artifact_sha TEXT NOT NULL,correction_sha TEXT NOT NULL,PRIMARY KEY(job,kind))')
    inputs={'split':split_sha,'pronunciation':pron_sha,'timing':timing_sha}
    for r in p.db.execute('SELECT * FROM acquired_compile_inputs WHERE job=?',(j,)):
        require(r['kind'] in inputs and inputs[r['kind']] in (None,r['artifact_sha']),'Conflicting retained compile evidence')
        inputs[r['kind']]=r['artifact_sha']
    h=claim.get('correction_sha')
    if h:
        c=json.loads(p.artifact(h).read_text());issue=p.db.execute('SELECT * FROM review_outbox WHERE id=?',(c['issue_id'],)).fetchone()
        require(issue is not None and issue['job']==j and issue['stage']=='compile' and issue['status']=='resolved' and issue['correction_sha']==h,'Invalid exact compile correction')
        a=c['artifact_sha'];v=json.loads(p.artifact(a).read_text())
        if v.get('format')=='ueben-pronunciation-inventory-request-1':
            evidence=json.loads(p.artifact(issue['evidence_sha']).read_text())
            require(evidence['reason']=='Source-bound pronunciation review needed; dictionary suggestions are not approval' and set(v)=={'format','source_sha','canonical_sha','method'} and v['method']=='request-locked-inventory' and v['canonical_sha'] in evidence['artifacts'] and inputs['pronunciation'] is None,'Invalid exact inventory request')
            canonical=json.loads(p.artifact(v['canonical_sha']).read_text());require(canonical['source_sha']==v['source_sha'],'Inventory request source differs')
            return inputs['split'],None,inputs['timing']
        kind={'ueben-verified-divisi-assignments-1':'split','ueben-verified-divisi-assignments-2':'split','ueben-reviewed-pronunciations-1':'pronunciation','ueben-reviewed-performance-timing-1':'timing','ueben-fixed-performance-timing-1':'timing'}.get(v.get('format'))
        require(kind is not None and inputs[kind] in (None,a),'Conflicting compile correction kind')
        evidence=json.loads(p.artifact(issue['evidence_sha']).read_text())
        expected={'split':'Explicit source-bound divided voice assignment needed','pronunciation':'Source-bound pronunciation review needed; dictionary suggestions are not approval','timing':'Source-bound performance timing review required; no silent flattening of score markings'}[kind]
        require(evidence['reason']==expected,'Compile correction does not match held review')
        # Full source/profile, assignment and phoneme validation still happens
        # at prepare_canonical/compile_review, never at the transport alone.
        with tx(p.db):
            p.owned(j,'compile',claim['token']);p.db.execute('INSERT OR IGNORE INTO acquired_compile_inputs VALUES(?,?,?,?)',(j,kind,a,h))
        inputs[kind]=a
    return inputs['split'],inputs['pronunciation'],inputs['timing']

def do_compile(p,claim,models,*,split_sha=None,pron_sha=None,timing_sha=None,require_timing_review=False):
    require(claim['stage']=='compile','Wrong compile claim');p.owned(claim['job'],'compile',claim['token'])
    profile=require_profile(p,claim['job']);direct_pron_sha=pron_sha;split_sha,pron_sha,timing_sha=_compile_inputs(p,claim,split_sha,pron_sha,timing_sha)
    layout=polyphony_layout(p,claim['job']);verified=dependency(p,claim['job'],'verify')
    # Never attempt a pitch-order guess or mark an expected musical review as
    # an infrastructure failure. Preserve exact source/verified chord heads.
    divided=[c for c in verified['chunks'] if any(len(e['p'])>1 for b in c['agreed']['bars'] for l in b['lanes'] for e in l['events'])]
    if divided and split_sha is None:
        evidence=[p.put_artifact(encoded(verified)),p.put_artifact(encoded(layout))]
        size=sum(p.artifact(h).stat().st_size for h in evidence)
        for h in [layout['source_sha'],*[c['spec']['crop_sha256'] for c in divided]]:
            n=p.artifact(h).stat().st_size
            if size+n>5*1024*1024:continue
            evidence.append(h);size+=n
            if h==layout['source_sha']:break
        return hold(p,claim,'Explicit source-bound divided voice assignment needed',evidence)
    canonical=prepare_canonical(p,claim,split_sha)
    rights=dependency(p,claim['job'],'rights');require(rights['source_sha']==canonical['source_sha'] and rights['private_render_permission'] is True,'Private render permission missing')
    source=p.artifact(canonical['source_sha']);xml=p.artifact(canonical['musicxml_sha']);mapping=json.loads(p.artifact(canonical['mapping_sha']).read_text())
    parsed=json.loads(p.artifact(canonical['parsed_sha']).read_text());canonical_sha=p.put_artifact(encoded(canonical))
    timing=None
    if timing_sha is None and require_timing_review:
        # The source scope is explicit even for constant tempo; no assumption
        # that a source with swing, rubato, fermatas or mixed meter is flat.
        evidence=[canonical_sha,canonical['parsed_sha']]
        if source.stat().st_size<=5*1024*1024:evidence.append(canonical['source_sha'])
        else:evidence.extend(c['crop_sha'] for c in layout['chunks'][:12])
        return hold(p,claim,'Source-bound performance timing review required; no silent flattening of score markings',evidence)
    if timing_sha is not None:
        timing=json.loads(p.artifact(timing_sha).read_text())
        if timing.get('format')=='ueben-fixed-performance-timing-1':
            require(timing=={'format':'ueben-fixed-performance-timing-1','source_sha':canonical['source_sha'],'canonical_sha':digest(canonical),'method':'independent-visual-performance-review'},'Fixed timing review differs')
        else:validate_timing(timing,canonical,parsed)

    # Artifact paths have no suffix; use the exact MusicXML bytes in a private
    # temporary file, not a filename supplied by the source.
    with tempfile.TemporaryDirectory(dir=p.root) as d:
        path=Path(d)/'canonical.musicxml';path.write_bytes(xml.read_bytes())
        draft=prep.draft(source,path,mapping,models)
        require(draft['score']==parsed,'Canonical performance changed')
        draft_sha=p.put_artifact(encoded(draft));canonical_sha=p.put_artifact(encoded(canonical))
        reviewed,pron_sha=_reviewed_pronunciations(p,claim,canonical,pron_sha)
        inventory=locked_pronunciation_inventory(models,parsed,canonical,profile)
        inventory_sha=p.put_artifact(encoded(inventory))
        if reviewed is None:
            return hold(p,claim,'Source-bound pronunciation review needed; dictionary suggestions are not approval',[canonical_sha,draft_sha,inventory_sha])
        issues=pronunciation_issues(parsed,reviewed,inventory)
        if issues:
            require(direct_pron_sha is None,'Explicit adapter pronunciation input failed locked inventory review')
            # Keep immutable original review in the outbox but release only
            # this rejected acquired pointer so a new reviewed correction
            # can repair it. No render or API work has started.
            p.db.execute('CREATE TABLE IF NOT EXISTS rejected_pronunciations(job TEXT NOT NULL,artifact_sha TEXT NOT NULL,issues_sha TEXT NOT NULL,PRIMARY KEY(job,artifact_sha))')
            issue_sha=p.put_artifact(encoded({'format':'ueben-pronunciation-rejection-1','canonical_sha':canonical_sha,'pronunciation_sha':pron_sha,'issues':issues}))
            with tx(p.db):
                p.owned(claim['job'],'compile',claim['token'])
                require(p.db.execute("DELETE FROM acquired_compile_inputs WHERE job=? AND kind='pronunciation' AND artifact_sha=?",(claim['job'],pron_sha)).rowcount==1,'Pronunciation review pointer changed')
                p.db.execute('INSERT OR IGNORE INTO rejected_pronunciations VALUES(?,?,?)',(claim['job'],pron_sha,issue_sha))
            return hold(p,claim,'Source-bound pronunciation review needed; dictionary suggestions are not approval',[canonical_sha,draft_sha,inventory_sha,pron_sha,issue_sha])
        draft.update(score_verified=True,render_permission_confirmed=True,reviewed_by='Source-bound independent verification',pronunciations=reviewed)
        job,meta=prep.compile_review(source,path,draft,models)
    if timing is not None:
        original_review=job['review_sha256']
        if timing['format']=='ueben-reviewed-performance-timing-1':job,meta=apply_timing(job,meta,canonical,parsed,timing)
        proof={'original_review_sha':original_review,'performance_timing_sha':digest(timing)}
        require(digest(timing)==timing_sha,'Timing evidence digest differs')
        job['review_sha256']=p.put_artifact(encoded(proof))

    require(job['source_sha256']==canonical['source_sha'] and job['musicxml_sha256']==canonical['musicxml_sha'] and job['synthesis_profile']==PROFILE,'Compiled job identity differs')
    frame=lambda t:round(t*job['sample_rate']/job['hop_size'])
    require([frame(s) for s in meta['starts']]==job['bar_frames'],'Compiled bar grid differs')
    require(sorted((i,n['start_frame'],n['end_frame'],n['midi']) for i,part in enumerate(job['parts']) for n in note_grid(part))==
            sorted((i,frame(t),frame(t+dur),pitch) for t,dur,i,pitches in meta['music'] for pitch in pitches),'Compiled note grid differs')
    output={'format':'ueben-pipeline-compile-1','canonical_sha':canonical_sha,'source_sha':canonical['source_sha'],'profile_sha':digest(profile),'review_sha':p.put_artifact(encoded(draft)),
            'pronunciation_evidence_sha':pron_sha,'performance_timing_sha':timing_sha,'native_job_sha':p.put_artifact(encoded(job)),'native_job_id':job_id(job),'metadata_sha':p.put_artifact(encoded(meta))}
    result=p.put_artifact(encoded(output));receipt(p,claim,result);return result
