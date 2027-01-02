"""Source-bound independent-voice scope review, not a transcription generator.

The metadata-only paired reader inspects the exact provided source systems and
states where a printed staff contains an independently timed voice. Never infer
notes, fill an absent voice with silence, or treat a pair's agreement as the
independent source verification gate. First review exact issues, then validate
complete scope and explicit part assignment using the existing adapter.
"""
from pipeline import digest,ishash,require
from pipeline_notation import validate_polyphony_plan

ROLES={'upper-solo-lower-chorus','lower-solo-upper-chorus','lower-divisi-upper-main','upper-divisi-lower-main'}
OTHER={'single-line','shared-rhythm','unknown'}


def expected_scope(layout,request):
    require(layout['format']=='ueben-pipeline-layout-1' and request['format']=='ueben-independent-voice-scope-request-1' and request['source_sha']==layout['source_sha'] and request['layout_sha']==digest(layout),'Source or layout scope differs')
    require(request['all_system_crop_shas']==[c['crop_sha'] for c in layout['chunks']] and request['anchor_crop_sha'] in request['all_system_crop_shas'],'Source crop scope differs')
    parents={g['lane'] for g in request['affected_cells']};known={l['lane'] for l in layout['manifest']['lanes']};require(parents and parents<=known,'Unknown affected staff')
    crops={}
    for c in layout['chunks']:
        require(c['spec']['crop_sha256']==c['crop_sha'] and c['spec']['source_sha256']==layout['source_sha'],'System source binding differs')
        require(parents<=set(c['spec']['lanes']),'Missing staff in exact system scope')
        for b in c['spec']['bars']:
            for parent in sorted(parents):
                k=(b['bar'],parent);require(k not in crops,'Duplicated reviewed cell');crops[k]=c['crop_sha']
    for g in request['affected_cells']:
        require(crops.get((g['bar'],g['lane']))==request['anchor_crop_sha'] and 'independent-voice' in g['kinds'],'Requested cell outside exact source anchor')
    return crops


def validate_reading(layout,request,reading,expected_sha):
    """Consume only a reading identity/hash persisted by the trusted adapter."""
    require(ishash(expected_sha) and digest(reading)==expected_sha,'Untrusted scope reading')
    require(set(reading)=={'format','reading_id','source_sha','layout_sha','request_sha','cells'} and reading['format']=='ueben-independent-scope-reading-1' and reading['source_sha']==layout['source_sha'] and reading['layout_sha']==digest(layout) and reading['request_sha']==digest(request),'Scope reading changed')
    require(isinstance(reading['reading_id'],str) and 1<=len(reading['reading_id'])<=128,'Missing independent reading identity')
    expected=expected_scope(layout,request);seen={}
    require(isinstance(reading['cells'],list) and len(reading['cells'])==len(expected),'Scope reading incomplete')
    for c in reading['cells']:
        require(isinstance(c,dict) and set(c)=={'crop_sha','bar','parent','role'} and type(c['bar']) is int and c['role'] in ROLES|OTHER,'Invalid scope cell')
        k=(c['bar'],c['parent']);require(k in expected and k not in seen and expected[k]==c['crop_sha'],'Wrong or duplicate source cell')
        seen[k]=c['role']
    require(set(seen)==set(expected),'Incomplete source scope')
    return seen


def compare_readings(layout,request,first,second,expected_hashes):
    require(isinstance(expected_hashes,(tuple,list)) and len(expected_hashes)==2 and len(set(expected_hashes))==2,'Two independently locked readings required')
    a,b=[validate_reading(layout,request,r,h) for r,h in zip((first,second),expected_hashes,strict=True)]
    require(first['reading_id']!=second['reading_id'],'Repeated reading identity')
    cells=expected_scope(layout,request);issues=[];observed={}
    for k in sorted(cells):
        bar,parent=k
        if a[k]!=b[k] or a[k]=='unknown':issues.append({'bar':bar,'parent':parent,'crop_sha':cells[k],'left':a[k],'right':b[k],'kind':'disagreement-or-unknown'})
        elif a[k] in ROLES:observed.setdefault(parent,{}).setdefault(a[k],[]).append(bar)
    for parent,by_role in observed.items():
        if len(by_role)!=1:issues.append({'parent':parent,'kind':'conflicting-roles','roles':sorted(by_role)})
    for g in request['affected_cells']:
        if a[(g['bar'],g['lane'])] not in ROLES or b[(g['bar'],g['lane'])] not in ROLES:
            # Even dual disagreement with the original detection is not proof
            # that the staff is monophonic; require exact source reread.
            issues.append({'parent':g['lane'],'bar':g['bar'],'crop_sha':request['anchor_crop_sha'],'kind':'trigger-not-confirmed'})
    proposal={'format':'ueben-independent-scope-proposal-1','source_sha':layout['source_sha'],'layout_sha':digest(layout),'request_sha':digest(request),'readings':list(expected_hashes),'issues':issues,'lanes':[]}
    if not issues:
        for parent,by_role in sorted(observed.items()):
            role,bars=next(iter(by_role.items()));proposal['lanes'].append({'parent':parent,'role':role,'bars':bars})
    return proposal


def reviewed_initial_plan(layout,request,proposal,review,expected_proposal_sha,expected_review_sha):
    """Build existing scope format only after explicit independent source review.

    This is no automatic approval. A source reviewer must confirm the complete
    coverage and the exact musical part mapping from the actual source. A later
    monotonic extension still uses the existing v2 gate and current crop draft.
    """
    require(ishash(expected_proposal_sha) and digest(proposal)==expected_proposal_sha and ishash(expected_review_sha) and digest(review)==expected_review_sha,'Untrusted reviewed scope artifacts')
    require(request.get('previous_scope_sha') is None,'Existing scope requires exact monotonic extension')
    require(proposal['format']=='ueben-independent-scope-proposal-1' and proposal['source_sha']==layout['source_sha'] and proposal['request_sha']==digest(request) and proposal['layout_sha']==digest(layout) and proposal['issues']==[] and proposal['lanes'],'Unresolved or foreign scope candidate')
    require(set(review)=={'format','source_sha','proposal_sha','method','assignments'} and review['format']=='ueben-independent-scope-approval-1' and review['source_sha']==layout['source_sha'] and review['proposal_sha']==expected_proposal_sha and review['method']=='independent-visual-source-review','Missing independent source-scope review')
    mapping=review['assignments'];require(isinstance(mapping,dict) and set(mapping)=={x['parent'] for x in proposal['lanes']},'Incomplete voice assignments')
    lanes=[]
    for l in proposal['lanes']:
        a=mapping[l['parent']];require(set(a)=={'lane','part','label'},'Explicit part mapping required');lanes.append({**l,**a})
    plan={'format':'ueben-polyphony-scope-1','source_sha':layout['source_sha'],'crop_sha':request['anchor_crop_sha'],'method':'independent-visual-source-review','lanes':lanes}
    return validate_polyphony_plan(layout,plan)
