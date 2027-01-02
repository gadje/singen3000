"""Original nonce speech; native regulated onsets; true rest between phrases.
No waveform cutting, global stretching, gating or overlap across source rests."""
from timed_native_audition import *
PHRASES=[(0,84,[('pɑ',3),('tu',19),('kɛ',36)]),(105,172,[('mɔ',110),('nɪ',125),('ʃa',142)])]
RESTS=[(84,105)]; TOTAL=172
SOURCE=hashlib.sha256(json.dumps({'phrases':PHRASES,'rests':RESTS,'total':TOTAL},ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def prepared(phrase):
    start,end,syllables=phrase; tokens=['<burst>','<hushed_whisper>']; groups=[]
    for i,(sy,onset) in enumerate(syllables):
        event_end=syllables[i+1][1] if i+1<len(syllables) else end
        e=PhoneEvent(SOURCE,f'{start}:{i}',onset,event_end,'speech_whisper',tuple(sy));encode_event(e,SID,inventory_sha256=LOCK)
        q=len(tokens);tokens.extend(sy);z=len(tokens);groups.append((q,z,onset));tokens.append(' ')
    ids=[SID[t] for t in tokens];prompt=STYLE['prompts']['malay_male']['whisper'];v=np.asarray(prompt['style'],np.float32);v[-1]=v[-1] or STYLE['human']['malay_male'];noise=np.random.default_rng(42).standard_normal((1,len(ids),3)).astype(np.float32)
    return tokens,groups,{'phonemes':np.array([ids],np.int64),'speaker':np.array([META['speakers'].index('malay_male')],np.int64),'language':np.array([META['langs'].index('de')],np.int64),'style':v[None],'noise':noise,'guide':np.array([prompt['guide']],np.float32)}

def allocate(phrase,tokens,groups,pred):
    start,end,_=phrase; natural=native_frames(pred,len(tokens));target=natural.copy();total_mel=int((end-start)*RATIO)+1
    if int(natural[:groups[0][0]].sum())!=round((groups[0][2]-start)*RATIO):raise ValueError('Native opening context cannot fit source onset')
    for i,(lo,hi,source_onset) in enumerate(groups):
        here=round((source_onset-start)*RATIO);next_=round((groups[i+1][2]-start)*RATIO) if i+1<len(groups) else total_mel
        n=next_-here;orig_group=int(natural[lo:hi].sum());orig_sep=int(natural[hi]);speech=orig_group if i+1==len(groups) else int(round(n*orig_group/(orig_group+orig_sep)))
        target[lo:hi]=allocate_bounded(natural[lo:hi],tokens[lo:hi],speech);sep=n-speech
        if not max(1,int(np.ceil(.50*orig_sep)))<=sep<=int(np.floor(1.60*orig_sep)):raise ValueError(f'Context duration {sep} outside conservative bounds for {orig_sep}')
        target[hi]=sep
    if target.sum()!=total_mel:raise ValueError('Wrong length')
    cumulative=np.cumsum(np.r_[0,target]); bound=[]
    for lo,hi,when in groups:
        wanted=round((when-start)*RATIO)
        if cumulative[lo]!=wanted:raise ValueError('Onset mismatch')
        exact=cumulative[lo]*HOP/SR+start*REHEARSAL_HOP/REHEARSAL_SR;bound.append({'source_attack_frame':when,'native_attack_frame':int(cumulative[lo]),'native_phone_end_frame':int(cumulative[hi]),'rounding_error_ms':(exact-when*REHEARSAL_HOP/REHEARSAL_SR)*1000,'phones':tokens[lo:hi],'native_frames_per_phone':natural[lo:hi].tolist(),'applied_frames_per_phone':target[lo:hi].tolist()})
    return target.astype(np.float32)[None],bound

def main():
    digs=create_graphs();probe=onnx_session(ROOT/'derived-duration-probe.onnx');ov=onnx_session(ROOT/'derived-duration-override.onnx');voc=onnx_session(ROOT/'model/voc.int8.onnx');original=onnx_session(ROOT/'model/am.int8.onnx');stem=np.zeros(TOTAL*REHEARSAL_HOP,np.float32);report=[]
    for phrase in PHRASES:
        start,end,_=phrase;tokens,groups,feed=prepared(phrase);raw=probe.run(None,feed);base=original.run(None,feed);identity=ov.run(None,{**feed,OVERRIDE:raw[2]})
        if any(not np.array_equal(a,b) for a,b in zip(raw[:2],base)) or any(not np.array_equal(a,b) for a,b in zip(raw[:2],identity[:2])):raise ValueError('Identity mismatch')
        d,b=allocate(phrase,tokens,groups,raw[2][0]);mel,f0,pred,fids=ov.run(None,{**feed,OVERRIDE:d});counts=np.bincount(fids[0],minlength=len(tokens))
        if not np.array_equal(counts,d[0].astype(int)) or not np.array_equal(raw[2],pred) or np.any(f0>1):raise ValueError('Frame or style mismatch')
        audio=balance(vocode(voc,mel,f0),'whisper');
        if len(audio)!=(int(counts.sum())-1)*HOP or periodic(audio)>.1:raise ValueError('Incorrect waveform length/whisper')
        out=resample_poly(audio,147,80).astype(np.float32);a=start*REHEARSAL_HOP;z=end*REHEARSAL_HOP;pad=z-a-len(out)
        tail=db(out[-round(.025*REHEARSAL_SR):]);lead=db(out[:round(.015*REHEARSAL_SR)])
        if not 0<=pad<round(HOP*REHEARSAL_SR/SR)+1 or tail>-55 or lead>-55:raise ValueError(f'Native phrase edge unsafe: leading {lead:.1f}, tail {tail:.1f}, pad {pad}')
        if np.any(stem[a:z]):raise ValueError('Overlap')
        stem[a:a+len(out)]=out;report.append(dict(source_phrase=phrase,tokens=tokens,native_durations=raw[2][0].astype(int).tolist(),applied_durations=d[0].astype(int).tolist(),regulator_frame_token_counts=counts.tolist(),bounds=b,native_unvoiced_fraction=float(np.mean(f0<=1)),periodic_wave_fraction=periodic(audio),resampled_samples=len(out),silent_tail_pad_samples=pad,start_rms_db=lead,tail_rms_db=tail,expected_phrase_samples=z-a))
    rests=[]
    for a,z in RESTS:
        data=stem[a*REHEARSAL_HOP:z*REHEARSAL_HOP]
        if np.any(data):raise ValueError('Explicit rest not exactly silent')
        rests.append({'source_frame_interval':[a,z],'samples':len(data),'max_abs':float(np.max(abs(data)))})
    result={'source_sha256':SOURCE,'model_hashes':digs,'phrases':report,'rests':rests,'total_samples':len(stem),'expected_samples':TOTAL*REHEARSAL_HOP,'identity_max_delta':0.0};(ROOT/'timed-phrase-segments-report.json').write_text(json.dumps(result,indent=2,ensure_ascii=False));print(json.dumps(result,indent=2,ensure_ascii=False));write(ROOT/'timed-phrase-segments.wav',REHEARSAL_SR,np.int16(stem*32767))
if __name__=='__main__':main()
