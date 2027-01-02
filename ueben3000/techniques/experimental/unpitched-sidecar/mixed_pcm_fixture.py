"""Synthetic-only alignment/composition fixture, never a renderer or player.

Checks exact source spans, true rest and held-phrase zeros, no overlap, complete
ordinary note and eligible phrase inputs. The supplied arrays are original
technical signals; acceptance here is not evidence of actual musical, phoneme
or acoustic QA, production eligibility, or genuine synthesis.
"""
import numpy as np
from technique_contract import digest,need,require_isolated_render,SR,HOP


def assemble_fixture(sidecar,expected_sha,timing,profiles,locks,normal_pcm,phrase_pcm):
    need(digest(sidecar)==expected_sha and sidecar['publication_allowed'] is False,'Foreign or publishable sidecar')
    need(digest(timing)==locks.timing_sha and digest(profiles)==locks.profiles_sha and sidecar['sample_rate']==SR and sidecar['hop_size']==HOP,'Timing/profile/grid mismatch')
    total=sidecar['frames_total']*HOP;timed={x['event_id']:x for x in timing['events']};ledger={x['event_id']:x for x in sidecar['full_event_ledger']}
    need(len(timed)==len(timing['events']) and set(timed)==set(ledger),'Incomplete exact source grid')
    parts={e['part'] for e in ledger.values()};need(set(normal_pcm)==parts,'Every exact ordinary stem is required')
    normal_masks={p:np.zeros(total,dtype=bool) for p in parts}
    for id in sidecar['normal_note_event_ids']:
        e,t=ledger[id],timed[id];need(e['kind']=='note' and e['part']==t['part'],'Not an ordinary note')
        a,b=t['start_frame']*HOP,t['end_frame']*HOP;m=normal_masks[e['part']];need(0<=a<b<=total and not m[a:b].any(),'Ordinary note overlap/outside grid');m[a:b]=True
    result={}
    for part in parts:
        a=np.asarray(normal_pcm[part]);need(a.dtype==np.int16 and a.shape==(total,),'Ordinary PCM is not exact mono int16 length')
        need(not np.any(a[~normal_masks[part]]) and np.max(np.abs(a.astype(np.int32)))<=29490,'Ordinary PCM leaked outside notes or exceeded peak guard');result[part]=a.copy()
    eligible={x['phrase_id'] for x in sidecar['phrases'] if x['status']=='isolated_experimental_render_candidate'};need(set(phrase_pcm)==eligible,'Eligible phrase inputs missing or held placeholder supplied')
    for id in sorted(eligible):
        x=require_isolated_render(sidecar,id,profiles,locks,expected_sha)['phrase'];a,b=x['start_frame']*HOP,x['end_frame']*HOP;part=x['part'];pcm=np.asarray(phrase_pcm[id]);need(0<=a<b<=total and pcm.dtype==np.int16 and pcm.shape==(b-a,),'Technique PCM exact span mismatch')
        need(not normal_masks[part][a:b].any() and not np.any(result[part][a:b]),'Technique collision with ordinary/other source audio')
        need(np.any(pcm) and np.max(np.abs(pcm.astype(np.int32)))<=29490,'Empty or clipped technique fixture');result[part][a:b]=pcm
    for x in sidecar['true_rests']:
        need(not np.any(result[x['part']][x['start_frame']*HOP:x['end_frame']*HOP]),'True rest contains PCM')
    for x in sidecar['phrases']:
        if x['phrase_id'] not in eligible:need(not np.any(result[x['part']][x['start_frame']*HOP:x['end_frame']*HOP]),'Held technique contains unauthorized PCM')
    return {'format':'ueben-synthetic-mixed-alignment-only-1','publication_allowed':False,'performance_approved':False,'held_phrase_ids':sidecar['holds'],'frames_total':sidecar['frames_total'],'samples_per_part':total,'source_sha':sidecar['source_sha'],'sidecar_sha':expected_sha},result
