"""Original pinned Tiny-TTS graph timing inspection only; no model weights modified.
Derived local graph exposes proven native length regulator duration and frame IDs.
"""
from pathlib import Path
import hashlib, json
import onnx
from onnx import helper, TensorProto
import numpy as np
ROOT=Path(__file__).parent
BASE=ROOT/'model/am.int8.onnx'
EXPECTED='abbcfa4dc48a5f1986c97a3964894e417db7fd638e8dca6d6b9c73ac982bf7d1'
DUR='/Mul_27_output_0';FRAME_IDS='/Clip_1_output_0';OVERRIDE='reviewed_duration_frames'
CONSUMERS={'/CumSum','/Sub_7','/GatherElements_1'}

def sha(file):return hashlib.sha256(file.read_bytes()).hexdigest()

def create_graphs():
    if sha(BASE)!=EXPECTED:raise ValueError('Pinned upstream graph hash changed; stop')
    m=onnx.load(BASE);g=m.graph;found={n.name for n in g.node if DUR in n.input}
    if found!=CONSUMERS:raise ValueError('Length regulator graph topology has changed')
    if any(v.name in (DUR,FRAME_IDS) for v in g.output):raise ValueError('Unexpected original graph output')
    g.output.extend([helper.make_tensor_value_info(DUR,TensorProto.FLOAT,[1,'n']), helper.make_tensor_value_info(FRAME_IDS,TensorProto.INT64,[1,'t'])]);onnx.checker.check_model(m)
    probe=ROOT/'derived-duration-probe.onnx';onnx.save(m,probe)
    g.input.append(helper.make_tensor_value_info(OVERRIDE,TensorProto.FLOAT,[1,'n']));renamed=[]
    for node in g.node:
        if node.name in CONSUMERS:
            for i,v in enumerate(node.input):
                if v==DUR:node.input[i]=OVERRIDE;renamed.append(node.name)
    if set(renamed)!=CONSUMERS or len(renamed)!=3:raise ValueError('Unexpected regulator rewiring')
    onnx.checker.check_model(m);forced=ROOT/'derived-duration-override.onnx';onnx.save(m,forced)
    if sha(BASE)!=EXPECTED:raise ValueError('Original graph modified')
    return {'native':sha(BASE),'probe':sha(probe),'override':sha(forced),'consumers':sorted(renamed)}
if __name__=='__main__':print(json.dumps(create_graphs(),indent=2))
