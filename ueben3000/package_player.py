"""Package an approved, private render for the existing protected Site player."""
import argparse
import base64
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import tempfile
import zlib

from job_format import job_id
from score_prepare import data_sha, read_json, write_new
from score_xml import digest, need
from worker import check_output

ROOT=Path(__file__).resolve().parent
LIMIT=22*1024*1024


def checked_png(path):
    need(path.is_file() and 0<path.stat().st_size<=8*1024*1024,'Invalid PNG size')
    b=path.read_bytes(); need(b[:8]==b'\x89PNG\r\n\x1a\n','Expected score-system PNG')
    pos=8; header=False; data=False; end=False
    while pos+12<=len(b):
        n=struct.unpack_from('>I',b,pos)[0]; k=b[pos+4:pos+8]; stop=pos+12+n
        need(stop<=len(b),'Truncated PNG chunk')
        need(zlib.crc32(b[pos+4:stop-4])&0xffffffff==struct.unpack_from('>I',b,stop-4)[0],'PNG checksum failed')
        if not header:
            need(k==b'IHDR' and n==13,'Missing PNG header'); w,h=struct.unpack_from('>II',b,pos+8); need(0<w<=10000 and 0<h<=10000 and w*h<=30_000_000,'PNG dimensions too large'); header=True
        if k==b'IDAT': data=True
        pos=stop
        if k==b'IEND': end=True; break
    need(header and data and end and pos==len(b),'PNG incomplete or contains trailing data')
    return b


def layout_images(layout_path,source_sha,count,*,private_preview=False):
    layout=read_json(layout_path)
    need(layout.get('format')=='ueben-layout-1' and layout.get('source_sha256')==source_sha,'Score layout must bind exact source hash')
    need(layout.get('layout_verified') is True and (layout.get('distribution_permission_confirmed') is True or (private_preview is True and layout.get('distribution_permission_confirmed') is False and layout.get('private_preview_permission_confirmed') is True)) and isinstance(layout.get('reviewed_by'),str) and layout['reviewed_by'].strip(),'Score layout and explicit permitted use review required')
    systems=layout.get('systems'); need(isinstance(systems,list) and 1<=len(systems)<=500,'Score systems required')
    folder=layout_path.resolve().parent; images=[]; bars=0
    for s in systems:
        f=(folder/s['file']).resolve(); need(f.is_relative_to(folder),'Score image outside private layout directory')
        raw=checked_png(f); need(hashlib.sha256(raw).hexdigest()==s.get('sha256'),'Score image changed since review')
        p=s.get('bar_positions'); need(isinstance(p,list) and 2<=len(p)<=101 and all(type(v) in (float,int) and 0<=v<=1 for v in p) and all(a<b for a,b in zip(p,p[1:])),'Expected increasing normalised bar positions')
        bars+=len(p)-1; images.append([base64.b64encode(raw).decode(),p])
    need(bars==count,'Score image bars do not match score timeline')
    return layout,images


def mp3(wav,out,samples,rate,bitrate):
    common=['ffmpeg','-nostdin','-hide_banner','-v','error','-protocol_whitelist','file,pipe']
    subprocess.run([*common,'-i',str(wav),'-map_metadata','-1','-ac','1','-ar',str(rate),'-c:a','libmp3lame','-b:a',f'{bitrate}k','-write_xing','1','-y',str(out)],check=True,timeout=300)
    # Verify decoded gapless duration, not merely the MP3 container's padded duration.
    raw=out.with_suffix('.pcm')
    subprocess.run([*common,'-i',str(out),'-ac','1','-ar',str(rate),'-f','s16le','-y',str(raw)],check=True,timeout=300)
    decoded=raw.stat().st_size//2; raw.unlink()
    need(decoded==samples,f'MP3 decoded sample count differs: {decoded} vs {samples}')
    need(out.stat().st_size<=LIMIT,'Encoded stem exceeds player limit')
    return base64.b64encode(out.read_bytes()).decode()


def normalise_bound_metadata(meta,job):
    """Adapt a private, already-reviewed timed checkpoint without inventing notes.

    Call only after checking the exact metadata hash against the approved job.
    Original per-part onset/end/pitch must match every frame-quantised note.
    """
    if meta.get('format')=='Singen3000-1':return meta
    required={'title','composer','sha256','voices','bpm','starts','printedBars','rows','beatGrid','marks','notes'}
    need(set(meta)==required,'Unknown reviewed checkpoint metadata shape')
    need(len(meta['notes'])==len(meta['voices'])==len(job['parts']),'Checkpoint voice count differs')
    def frame(t):return round(t*job['sample_rate']/job['hop_size'])
    need([frame(x) for x in meta['starts']]==job['bar_frames'],'Checkpoint bar grid differs')
    music=[]
    from job_format import note_grid
    for i,(part,line) in enumerate(zip(job['parts'],meta['notes'])):
        verified=note_grid(part)
        need(len(line)==len(verified),'Checkpoint note count differs')
        for original,render in zip(line,verified):
            a,b,p=original['start'],original['end'],original['pitch']
            need((frame(a),frame(b),p)==(render['start_frame'],render['end_frame'],render['midi']),'Checkpoint note differs from reviewed render grid')
            music.append([a,b-a,i,[p]])
    result={k:v for k,v in meta.items() if k!='notes'}
    result['format']='Singen3000-1';result['music']=sorted(music,key=lambda n:(n[0],n[2]))
    return result

def pack(data,ident,metadata_path,layout_path,destination,bitrate):
    data=data.resolve(); need(len(ident)==64 and all(c in '0123456789abcdef' for c in ident),'Invalid job ID')
    with contextlib.closing(sqlite3.connect((data/'queue.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row; row=db.execute("SELECT * FROM jobs WHERE id=? AND state='Approved'",(ident,)).fetchone()
    need(row is not None,'Only an explicitly approved local render can be packaged')
    job=json.loads(row['payload']); need(job_id(job)==ident,'Invalid stored job identity')
    meta=read_json(metadata_path); need(data_sha(meta)==job.get('player_metadata_sha256'),'Player metadata does not match reviewed render input')
    need(meta.get('sha256')==job['source_sha256'] and len(meta['voices'])==len(job['parts']),'Player source/parts mismatch')
    output=(data/row['output']).resolve(); need(output.is_relative_to(data/'outputs'),'Unexpected render output path')
    report=check_output(output,job,ident)
    need(abs(meta['starts'][-1]-report['samples_per_part']/report['sample_rate'])<=job['hop_size']/job['sample_rate'],'Player/render timeline mismatch')
    meta=normalise_bound_metadata(meta,job)
    layout,images=layout_images(layout_path,job['source_sha256'],len(meta['printedBars']))
    audio=[]
    with tempfile.TemporaryDirectory(prefix='package-',dir=data) as temp:
        for p in report['parts']:
            audio.append(mp3(output/p['file'],Path(temp)/(p['part']+'.mp3'),report['samples_per_part'],report['sample_rate'],bitrate))
    payload={**meta,'scores':images,'audio':audio}
    raw=json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
    need(len(raw)<=LIMIT,'Player exceeds existing 22 MiB limit; review image compression or lower audio bitrate explicitly')
    subprocess.run(['node',str(ROOT/'validate_player.mjs')],input=raw,check=True,timeout=60)
    receipt={'format':'ueben-player-receipt-1','source_sha256':job['source_sha256'],'job_id':ident,'payload_sha256':hashlib.sha256(raw).hexdigest(),'size_bytes':len(raw),'mp3_bitrate_kbps':bitrate,'samples_per_part':report['samples_per_part'],'sample_rate':report['sample_rate'],'layout_sha256':data_sha(layout),'distribution_permission_confirmed':True,'reviewed_by':layout['reviewed_by'],'status':'Prepared, not published'}
    receipt_path=destination.with_name(destination.name+'.receipt.json')
    need(not destination.exists() and not receipt_path.exists(),'Use a new private destination')
    with destination.open('xb') as f: f.write(raw)
    write_new(receipt_path,receipt)
    return receipt


if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--data',required=True,type=Path); p.add_argument('--job-id',required=True); p.add_argument('--metadata',required=True,type=Path); p.add_argument('--layout',required=True,type=Path); p.add_argument('--out',required=True,type=Path); p.add_argument('--bitrate',type=int,choices=(64,80,96,112,128),default=96)
    a=p.parse_args(); result=pack(a.data,a.job_id,a.metadata,a.layout,a.out,a.bitrate); print(json.dumps(result,indent=2))
