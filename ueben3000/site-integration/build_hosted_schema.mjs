/** Emit code-only additive migrations into a NEW disposable directory.
 * Compare with the actual deployed migration history before copying; never
 * run schema creation in an HTTP request or overwrite existing migrations.
 */
import fs from 'node:fs';import path from 'node:path';
import {MEMBER_DDL} from './worker/member-api.js';
import {VISIBILITY_DDL} from './worker/member-visibility.js';
import {SLOT_DDL} from './worker/revision-publish.js';
import {REVIEW_DDL} from './worker/review-relay.js';
import {RECOVERY_DDL} from './worker/review-recovery.js';
const [out,mode,...rest]=process.argv.slice(2);
if(!out||!['member','private-review'].includes(mode)||rest.length||fs.existsSync(out))throw Error('Usage: build_hosted_schema.mjs NEW_DIRECTORY member|private-review');
const statements=mode==='member'?[...MEMBER_DDL,...VISIBILITY_DDL,SLOT_DDL]:[REVIEW_DDL,RECOVERY_DDL];
if(!statements.every(x=>/^CREATE (TABLE|INDEX) IF NOT EXISTS /.test(x)))throw Error('Non-additive migration refused');
fs.mkdirSync(out,{recursive:false});fs.writeFileSync(path.join(out,'candidate-additive.sql'),statements.map(x=>x+';').join('\n--> statement-breakpoint\n')+'\n');
console.log('Code-only schema candidate, not applied. Compare exact existing migration history.');
