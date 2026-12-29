// Runs the real inline detail renderer without network or browser dependencies.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '..', 'taxon', 'index.html'), 'utf8');
const match = html.match(/<script>\s*([\s\S]*?)<\/script>/);
assert.ok(match, 'inline taxon renderer exists');
const boot = /boot\(\)\.catch\(err=>\{console\.error\('Plant detail initialization failed:',err\);state='error';render\(\)\}\);/;
assert.ok(boot.test(match[1]), 'instrument only the final boot call');
const script = match[1].replace(boot, 'window.testRender=(record,pendingRecords)=>{rec=record;pending={[record.id]:pendingRecords};state="done";render();};');
function render(lang, evidence, pending=[]) {
  const nodes = new Map();
  function node(key) {
    if (!nodes.has(key)) nodes.set(key, {innerHTML:'',textContent:'',addEventListener(){},querySelector(){return null;}});
    return nodes.get(key);
  }
  const document = {documentElement:{lang},head:{appendChild(x){return x;}},getElementById:node,querySelector:node,createElement:()=>({})};
  const window = {addEventListener(){}};
  vm.runInNewContext(script,{window,document,location:{origin:'https://example.com',pathname:'/taxon/',href:'https://example.com/taxon/'},console,URLSearchParams});
  window.testRender({id:'gbif:123',scientific:'Testus plantus',feeding_evidence:evidence},pending);
  return node('view').innerHTML;
}
const wild={type:'wild_feeding_observation',verification:'reviewed_source_record',tortoise:'Testudo graeca',source:'Example',study:'same',reported_name:'Testus plantus'};
const captive={...wild,type:'captive_feeding_record',verification:'abstract_checked'};
const community={...wild,type:'community_report',verification:'community_report_unverified'};
const guideline={...wild,type:'husbandry_recommendation',verification:'guideline_full_text_verified'};
const pending={tortoise:{ko:'거북',en:'Tortoise'},location:{ko:'지역',en:'Location'},period:{ko:'기간',en:'Period'},method_text:{ko:'방법',en:'Method'},citation:'Pending example',locator:'p. 1'};
function stat(s,label,count) { assert.ok(s.includes('<span>'+label+'</span><strong>'+count+'</strong>'),label+' = '+count); }
let s=render('en',[wild]);
stat(s,'Linked evidence records','1 record');
stat(s,'Wild and captive feeding records','1 record');
stat(s,'Original checked','1 record');
assert.ok(s.includes('View 1 record'));
assert.ok(s.includes('Original source checked and reviewed'));
assert.ok(!/\b1 (?:sources|records)\b/.test(s));
s=render('en',[wild,captive,community,guideline],[pending]);
stat(s,'Linked evidence records','5 records');
stat(s,'Wild and captive feeding records','2 records');
stat(s,'Original checked','2 records');
assert.ok(s.includes('Needs rechecking 1'));
assert.ok(s.includes('Feeding records under review 1'));
assert.ok(s.includes('Keeper, community or video reports 1'));
s=render('en',[community]);
stat(s,'Wild and captive feeding records','0 records');
stat(s,'Original checked','0 records');
s=render('en',[],[pending]);
stat(s,'Linked evidence records','1 record');
assert.ok(s.includes('Feeding records under review 1'));
s=render('en',[]);
stat(s,'Linked evidence records','0 records');
assert.ok(s.includes('View 0 records'));
s=render('ko',[wild,captive,community]);
stat(s,'연결된 근거 기록','3건');
stat(s,'야생·사육 섭식 기록','2건');
stat(s,'원문 확인','1건');
assert.ok(s.includes('근거 기록 3건 자세히 보기'));
assert.ok(s.includes('급여 안전성 미확정'));
console.log('PASS: English singular/plural, Korean, same-source records, community exclusion, review-only, zero-record and safety wording');
