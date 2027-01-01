"""Compile verified chord-head notation to explicit voice lanes.

This produces source-bound canonical MusicXML/mapping. It does not by itself
complete the compile stage: exact runtime/phoneme and timeline verification
must follow. No divisi is guessed using pitch ordering or harmony.
"""
import tempfile,json
from pathlib import Path
from pipeline import require,digest
from pipeline_intake import encoded
from pipeline_notation import dependency
from gpt_score import musicxml_and_mapping,validate_manifest
from job_format import PARTS
from score_xml import score

def canonicalize(layout,verified,split=None):
    require(layout['format']=='ueben-pipeline-layout-1' and verified['format']=='ueben-pipeline-verified-notation-1' and verified['score_verified'] is True and verified['source_sha']==layout['source_sha'] and verified['layout_sha']==digest(layout),'Missing verified source notation')
    m=json.loads(json.dumps(layout['manifest']));bars=[b for c in verified['chunks'] for b in c['agreed']['bars']];require([b['bar'] for b in bars]==[b['bar'] for b in m['bars']],'Canonical bar coverage differs')
    original={l['lane']:l for l in m['lanes']};split=split or {};require(set(split)<=set(original),'Unknown divided source lane')
    voices={};render_lanes=[]
    for lane,l in original.items():
        data=split.get(lane)
        if data is None: voices[lane]=[l];render_lanes.append(l);continue
        require(set(data)=={'voices','events'} and isinstance(data['voices'],list) and len(data['voices'])>=2,'Explicit divided voices missing')
        assigned=[]
        for v in data['voices']:
            require(set(v)=={'lane','part','label'} and v['part'] in PARTS,'Invalid explicit divided voice')
            v={**v,'written_to_sounding_octaves':l['written_to_sounding_octaves']};assigned.append(v);render_lanes.append(v)
        voices[lane]=assigned
    require(len({x['lane'] for x in render_lanes})==len(render_lanes) and len({x['part'] for x in render_lanes})==len(render_lanes),'Duplicate rendered voice')
    output=[];seen=set()
    for bar in bars:
        out={l['lane']:[] for l in render_lanes}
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
                    pitch=a['pitch'];out[v['lane']].append({'kind':'note' if pitch else 'rest','pitch':pitch,'quarters_numerator':e['n'],'quarters_denominator':e['d'],'lyric':e['l'] if pitch else None,'syllabic':e['sy'] if pitch else None,'tie_start':a['tie_start'],'tie_stop':a['tie_stop'],'uncertain':False})
        output.append({'bar':bar['bar'],'lanes':[{'lane':l['lane'],'events':out[l['lane']]} for l in render_lanes]})
    require(seen=={(l,k) for l,v in split.items() for k in v['events']},'Extra or missing divided events');m['lanes']=render_lanes;validate_manifest(m)
    xml,mapping=musicxml_and_mapping(m,output)
    # The existing strict MusicXML parser catches cross-measure per-voice ties,
    # exact durations, non-overlap, octave conversion and lane mapping.
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'canonical.musicxml';f.write_bytes(xml);parsed=score(f,mapping)
    return xml,mapping,parsed

def prepare_canonical(p,claim,split_sha=None):
    require(claim['stage']=='compile','Wrong compile stage');p.owned(claim['job'],'compile',claim['token']);layout=dependency(p,claim['job'],'layout');verified=dependency(p,claim['job'],'verify');split=None
    if split_sha is not None:
        r=json.loads(p.artifact(split_sha).read_text());require(set(r)=={'format','source_sha','verified_sha','assignments','method'} and r['format']=='ueben-verified-divisi-assignments-1' and r['source_sha']==verified['source_sha'] and r['verified_sha']==digest(verified) and r['method']=='independent-visual-source-review','Unverified divided voice assignment');split=r['assignments']
    xml,mapping,parsed=canonicalize(layout,verified,split);return {'source_sha':verified['source_sha'],'verified_sha':digest(verified),'musicxml_sha':p.put_artifact(xml),'mapping_sha':p.put_artifact(encoded(mapping)),'parsed_sha':p.put_artifact(encoded(parsed)),'split_sha':split_sha}
