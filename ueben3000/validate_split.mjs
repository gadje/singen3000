import {checkMetadata} from './site-integration/worker/pieces.js';
import {checkDescriptors,MANIFEST_MAX} from './site-integration/worker/split-storage.js';
const chunks=[];let total=0;
for await(const chunk of process.stdin){total+=chunk.length;if(total>MANIFEST_MAX)throw Error('Manifest too large');chunks.push(chunk);}
const d=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(chunks)));checkDescriptors(d);checkMetadata(d.metadata);
console.log('Split manifest validated');
