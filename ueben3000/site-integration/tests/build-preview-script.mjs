import {readFileSync,writeFileSync} from 'node:fs';
const script=readFileSync(new URL('../worker/preview-ui.js',import.meta.url),'utf8');
writeFileSync(new URL('./preview-script-generated.mjs',import.meta.url),'export const previewScript='+JSON.stringify(script)+';\n');
