"""Generate exact source-bound display images with independently reviewed bar coordinates."""
import json,tempfile
from pathlib import Path
from pipeline import require,digest
from pipeline_intake import encoded
from pipeline_notation import dependency,polyphony_layout,hold,receipt
from package_player import checked_png

def do_display(p,claim,geometry_sha=None):
    require(claim['stage']=='display','Wrong display claim');p.owned(claim['job'],'display',claim['token'])
    layout=polyphony_layout(p,claim['job']);verified=dependency(p,claim['job'],'verify')
    require(verified['source_sha']==layout['source_sha'] and verified['layout_sha']==digest(layout) and verified['score_verified'] is True,'Unverified display source')
    if claim.get('correction_sha'):
        c=json.loads(p.artifact(claim['correction_sha']).read_text());require(c['format']=='ueben-review-correction-1','Wrong display correction');geometry_sha=c['artifact_sha']
    if geometry_sha is None:
        return hold(p,claim,'Review actual bar boundaries on exact system crops',[p.put_artifact(encoded(layout)),*[c['crop_sha'] for c in layout['chunks'][:12]]])
    g=json.loads(p.artifact(geometry_sha).read_text())
    require(set(g)=={'format','source_sha','layout_sha','method','systems'} and g['format']=='ueben-display-geometry-1' and g['source_sha']==layout['source_sha'] and
            g['layout_sha']==digest(layout) and g['method'] in ('verified-existing-source-geometry','independent-visual-source-review') and len(g['systems'])==len(layout['chunks']),'Display evidence scope differs')
    systems=[];covered=[]
    for i,(s,c) in enumerate(zip(g['systems'],layout['chunks'])):
        bars=[b['bar'] for b in c['spec']['bars']]
        require(set(s)=={'crop_sha','bars','bar_positions'} and s['crop_sha']==c['crop_sha'] and s['bars']==bars,'Wrong source crop/bar assignment')
        pos=s['bar_positions'];require(isinstance(pos,list) and len(pos)==len(bars)+1 and all(type(x) in (float,int) and 0<=x<=1 for x in pos) and all(a<b for a,b in zip(pos,pos[1:])),'Unverified bar boundary order')
        checked_png(p.artifact(c['crop_sha']));systems.append({'file':f'system-{i:04d}.png','sha256':c['crop_sha'],'bars':bars,'bar_positions':pos});covered.extend(bars)
    require(covered==[b['bar'] for b in layout['manifest']['bars']],'Display does not cover verified score')
    h=p.put_artifact(encoded({'format':'ueben-pipeline-display-1','source_sha':layout['source_sha'],'layout_sha':digest(layout),'geometry_sha':geometry_sha,'systems':systems}))
    receipt(p,claim,h);return h

def materialize_layout(p,job,directory,*,private_preview=False):
    d=dependency(p,job,'display');rights=dependency(p,job,'rights')
    require(rights['source_sha']==d['source_sha'] and rights['private_render_permission'] is True and (rights['distribution_permission'] is True or private_preview is True),'Exact private rendering or distribution permission required')
    directory=Path(directory);directory.mkdir(mode=0o700)
    out=[]
    for s in d['systems']:
        f=directory/s['file'];require(f.parent==directory and not f.exists(),'Invalid display output')
        f.write_bytes(checked_png(p.artifact(s['sha256'])));out.append({k:s[k] for k in ('file','sha256','bar_positions')})
    path=directory/'layout.json';path.write_bytes(encoded({'format':'ueben-layout-1','source_sha256':d['source_sha'],'layout_verified':True,'distribution_permission_confirmed':rights['distribution_permission'],'private_preview_permission_confirmed':private_preview is True,'reviewed_by':'Source-bound independent verification','systems':out}));return path
