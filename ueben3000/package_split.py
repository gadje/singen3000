"""Private 96 kbps split package from an explicitly approved local render."""
import argparse,contextlib,hashlib,json,os,sqlite3,subprocess,tempfile
from pathlib import Path
from package_player import layout_images,normalise_bound_metadata,mp3
from job_format import job_id,note_grid
from score_prepare import data_sha,read_json,write_new
from worker import check_output
from score_xml import need

ROOT=Path(__file__).resolve().parent
LIMIT=22*1024*1024;STEM_MAX=20*1024*1024;TOTAL_MAX=160*1024*1024
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def pack(data,ident,metadata_path,layout_path,destination,*,private_preview=False):
    data=data.resolve();destination=destination.resolve();need(not destination.exists(),'Use a new private destination')
    with contextlib.closing(sqlite3.connect((data/'queue.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row;row=db.execute("SELECT * FROM jobs WHERE id=? AND state='Approved'",(ident,)).fetchone()
    need(row is not None,'Only an explicitly approved local render may be packaged')
    job=json.loads(row['payload']);need(job_id(job)==ident,'Invalid stored job identity')
    meta=read_json(metadata_path);need(data_sha(meta)==job.get('player_metadata_sha256'),'Player metadata does not match reviewed render input')
    need(meta.get('sha256')==job['source_sha256'] and len(meta['voices'])==len(job['parts']),'Player source/parts mismatch')
    output=(data/row['output']).resolve();need(output.is_relative_to(data/'outputs'),'Unexpected render output path')
    report=check_output(output,job,ident)
    need(abs(meta['starts'][-1]-report['samples_per_part']/report['sample_rate'])<=job['hop_size']/job['sample_rate'],'Player/render timeline mismatch')
    meta=normalise_bound_metadata(meta,job)
    frame=lambda t:round(t*job['sample_rate']/job['hop_size'])
    need([frame(x) for x in meta['starts']]==job['bar_frames'],'Player bar frame grid differs')
    expected=sorted((i,n['start_frame'],n['end_frame'],n['midi']) for i,p in enumerate(job['parts']) for n in note_grid(p))
    actual=sorted((i,frame(t),frame(t+dur),pitch) for t,dur,i,pitches in meta['music'] for pitch in pitches)
    need(actual==expected,'Player note grid differs from verified render')
    layout,images=layout_images(layout_path,job['source_sha256'],len(meta['printedBars']),private_preview=private_preview)
    need('audio' not in meta,'Unexpected pre-existing audio in metadata')
    metadata={**meta,'scores':images}
    with tempfile.TemporaryDirectory(prefix='.split-package-',dir=destination.parent) as tmp:
        stage=Path(tmp)/'package';stage.mkdir(mode=0o700);audio=[]
        for i,p in enumerate(report['parts']):
            f=stage/f'part-{i}.mp3'
            mp3(output/p['file'],f,report['samples_per_part'],report['sample_rate'],96)
            need(64<=f.stat().st_size<=STEM_MAX,'Stem exceeds split limit')
            audio.append({'part':i,'bytes':f.stat().st_size,'sha256':sha(f)})
        need(sum(x['bytes'] for x in audio)<=TOTAL_MAX,'Audio exceeds split total')
        manifest={'format':'UEBEN-SPLIT-1','metadata':metadata,'audio':audio}
        raw=json.dumps(manifest,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
        need(len(raw)<=LIMIT,'Score manifest exceeds independent manifest limit')
        subprocess.run(['node',str(ROOT/'validate_split.mjs')],input=raw,check=True,timeout=60)
        (stage/'manifest.json').write_bytes(raw)
        receipt={'format':'ueben-player-receipt-split-1','source_sha256':job['source_sha256'],'job_id':ident,'payload_sha256':hashlib.sha256(raw).hexdigest(),'size_bytes':len(raw),'mp3_bitrate_kbps':96,'sample_rate':report['sample_rate'],'samples_per_part':report['samples_per_part'],'layout_sha256':data_sha(layout),'distribution_permission_confirmed':layout['distribution_permission_confirmed'],'reviewed_by':layout['reviewed_by'],'status':'Prepared, not published','audio':audio}
        if layout['distribution_permission_confirmed'] is False:
            need(private_preview is True and layout.get('private_preview_permission_confirmed') is True,'Private-only scope required')
            receipt['private_preview_only']=True
        write_new(stage/'receipt.json',receipt)
        stage.rename(destination)
    return receipt
if __name__=='__main__':
    os.umask(0o077);p=argparse.ArgumentParser(description=__doc__)
    for name in ('data','metadata','layout','out'):p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--job-id',required=True);a=p.parse_args()
    print(json.dumps(pack(a.data,a.job_id,a.metadata,a.layout,a.out),indent=2))
