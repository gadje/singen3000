// Use the original Site's exact validator, not a second approximate schema.
import { checkPiece } from './site-source/worker/pieces.js';
import { readFileSync } from 'node:fs';
const raw=readFileSync(0);
if(raw.length>22*1024*1024)throw Error('Player exceeds existing 22 MiB limit');
checkPiece(JSON.parse(raw.toString('utf8')));
console.log('Existing Singen3000-1 validator passed');
