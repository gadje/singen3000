"""Verify every native graph against the exact, hash-locked bank archives.

Do not install or download in the render process. Existing private archives are
the provenance for duration/pitch graph hashes not in the older 58-file lock.
"""
from pathlib import Path
import hashlib, json, zipfile
import yaml

MANIFEST_SHA='a74f2ba621430d11eeb130270503f6f931e029374c68d6ae1732efdb161204b6'
PREFERENCES_SHA='76b5e55d9a94951fb02b67d7ae6bbb598466375397d99bec816e0660f6202c47'
SHISA='Shisakune-Demo_CN&EN&JP_v4.5.1'
KIIRO='kiiro/低音キイロDIFFSINGER Ver. 1.31/Configs'
BANKS={
 'shisa.zip':('Shisakune Demo 4.5.1','',[(SHISA,'symphonic'),(SHISA,'smooth')],['dsdur','dspitch','dsvariance']),
 'kiiro.zip':('Hikuine Kiiro 1.31','kiiro',[(KIIRO,'embeds/KiiroSoft')],['dsdur','dspitch','dsvariance']),
 'alex.zip':('Alex Floarea [ETERNAL] DS Wave 7','',[('Alex_Floarea_DS','embeds/Awaken')],['dsdur','dspitch','dsvariance']),
 'TIGER_DS_v106.zip':('TIGER DS v106','tiger',[('tiger','tiger_disco')],['dsdur','dspitch']),
}

def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def under(path,root):
    resolved=path.resolve(strict=True)
    if not resolved.is_relative_to(root) or not path.is_file() or path.is_symlink():
        raise ValueError('Unsafe or missing model file')
    return resolved

def check_legacy(runtime):
    if sha(runtime/'runtime-manifest.json')!=MANIFEST_SHA or sha(runtime/'preferences.json')!=PREFERENCES_SHA:
        raise ValueError('Runtime lock or preferences mismatch')
    m=json.loads((runtime/'runtime-manifest.json').read_text())
    files={'renderer.py':m['renderer_sha256'],**m['configuration_sha256']}
    for voice in m['voices']: files.update(voice['sha256'])
    for name,digest in files.items():
        path=under(runtime/name,runtime)
        if sha(path)!=digest: raise ValueError(f'Legacy runtime fingerprint mismatch: {name}')
    return m

def entry_hash(z,name):
    matches=[i for i in z.infolist() if i.filename==name]
    if len(matches)!=1 or matches[0].is_dir(): raise ValueError(f'Missing/ambiguous native archive member: {name}')
    with z.open(matches[0]) as f: return hashlib.file_digest(f,'sha256').hexdigest()

def verify(runtime):
    runtime=runtime.resolve(strict=True); models=(runtime/'models').resolve(strict=True)
    if not models.is_relative_to(runtime) or (runtime/'models').is_symlink(): raise ValueError('Unsafe model root')
    m=check_legacy(runtime); verified={}
    # Archives remain private on the volume. Never assume an installed model
    # directory alone proves identity, or replace it using an unverified URL.
    archives=(runtime.parent/'archives').resolve(strict=True)
    if not archives.is_relative_to(runtime.parent): raise ValueError('Unsafe archives root')
    for filename,(name,prefix,voices,kinds) in BANKS.items():
        archive=under(archives/filename,archives)
        expected=('2d02e8151da6f3367c27fcfb53a45ad2b3299c5dbfa66b7ea8240975f8f47afe' if prefix=='tiger' else m['runtime_sources'][name]['archive_sha256'])
        if sha(archive)!=expected: raise ValueError(f'Bank archive SHA mismatch: {filename}')
        with zipfile.ZipFile(archive) as z:
            def check(path):
                full=under(path,models); relative=full.relative_to(models)
                if prefix: relative=relative.relative_to(prefix)
                ident=str(full.relative_to(runtime))
                if ident not in verified:
                    digest=entry_hash(z,relative.as_posix())
                    if sha(full)!=digest: raise ValueError(f'Native model fingerprint mismatch: {ident}')
                    verified[ident]=digest
                return full
            for base,speaker in voices:
                for kind in kinds:
                    folder=models/base/kind
                    config=yaml.safe_load(check(folder/'dsconfig.yaml').read_text(encoding='utf-8-sig'))
                    keys=['phonemes','linguistic',{'dsdur':'dur','dspitch':'pitch','dsvariance':'variance'}[kind]]
                    if config.get('use_lang_id'):keys.append('languages')
                    for key in keys: check(folder/config[key])
                    speakers=config.get('speakers',[])
                    matches=[x for x in speakers if x==speaker or x.split('/')[-1]==speaker.split('/')[-1]]
                    if not matches and len(speakers)==1: matches=speakers
                    if len(matches)==1:
                        embed=folder/(matches[0]+'.emb')
                        if embed.is_file(): check(embed)
                        # If graph declares a speaker input, Native/NativeVariance also
                        # require the exact matching embedding; no default on that path.
    return verified
