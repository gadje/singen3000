import {gate} from './access.js'
import manifest from './manifest.json'
import gateSource from './gate.html?raw'
import source from './pieces.js?raw'
import appearance from '../theme.html?raw'
const [head,menu]=appearance.split('<!--menu-->')
const html=gateSource.replace('<main>',()=>head+'<main class="unlock">')
 .replace('<strong>Singen3000</strong>',label=>'<div class="appearanceRow">'+label+menu+'</div>')
 .replace('/*VALIDATOR*/',()=> 'const checkPiece='+source.slice(source.indexOf('function checkPiece'),source.indexOf('export async function pieces'))+';')
export default {fetch(request:Request,env:Cloudflare.Env){return gate(request,env,manifest,html)}}
