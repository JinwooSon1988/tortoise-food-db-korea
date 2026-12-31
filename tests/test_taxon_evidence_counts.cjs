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
const script = match[1].replace(boot, 'window.testRender=(record,pendingRecords,leads)=>{rec=record;pending={[record.id]:pendingRecords};researchLeads={[record.id]:{literature_leads:leads}};state="done";render();};');
function render(lang, evidence, pending=[], leads=[]) {
  const nodes = new Map();
  function node(key) {
    if (!nodes.has(key)) nodes.set(key, {innerHTML:'',textContent:'',addEventListener(){},querySelector(){return null;}});
    return nodes.get(key);
  }
  const document = {documentElement:{lang},head:{appendChild(x){return x;}},getElementById:node,querySelector:node,createElement:()=>({})};
  const window = {addEventListener(){}};
  vm.runInNewContext(script,{window,document,location:{origin:'https://example.com',pathname:'/taxon/',href:'https://example.com/taxon/'},console,URLSearchParams});
  window.testRender({id:'gbif:123',scientific:'Testus plantus',feeding_evidence:evidence,research:{status:evidence.length&&evidence.every(e=>e.type==='local_ecological_knowledge')?'interview_report_in_full_text':'evidence_checked_in_full_text',corpus:'reviewed-records'}},pending,leads);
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

 // Real catalog regression: every linked nutrition/toxicity record must appear in
 // its dedicated visible section, and non-observation-only evidence must not be
 // presented as if no source existed.
const catalogDir=path.join(__dirname,'..','data','plant-catalog');
const catalog=fs.readdirSync(catalogDir).filter(f=>/^taxa-\d{2}\.json$/.test(f)).flatMap(f=>JSON.parse(fs.readFileSync(path.join(catalogDir,f),'utf8')).records);
const observations=['wild_feeding_observation','captive_feeding_record','community_report','video_observation'];
const real=catalog.filter(r=>r.feeding_evidence.some(e=>e.type==='nutrition'||e.type==='toxicity'||e.nutrition||e.toxicity));
assert.ok(real.length>=5,'known nutrition and risk records present');
for(const lang of ['en','ko']){
 for(const r of real){
  const markup=render(lang,r.feeding_evidence);
  const nut=markup.match(/<section class="panel" id="nutrition"[\s\S]*?<\/section>/)?.[0];
  assert.ok(nut,r.scientific+' nutrition section');
  const nutrients=r.feeding_evidence.filter(x=>x.nutrition);
  if(nutrients.length){
   assert.ok(!nut.includes('nutrition-missing'),r.scientific+' falsely shown as missing');
   assert.equal((nut.match(/class="data-record"/g)||[]).length,nutrients.length);
   for(const e of nutrients){
    for(const v of Object.values(e.nutrition.values||{}))assert.ok(nut.includes('<dd>'+v+'</dd>'),r.scientific+' missing value '+v);
    assert.ok(nut.includes(e.nutrition.part[lang]),r.scientific+' missing analytical part');
    assert.ok(nut.includes(e.locator.replaceAll('&','&amp;').replaceAll("'",'&#39;').replaceAll('"','&quot;').replaceAll('<','&lt;').replaceAll('>','&gt;')),r.scientific+' missing source locator');
   }
  }else assert.ok(nut.includes('nutrition-missing'));
  const toxic=r.feeding_evidence.filter(x=>x.toxicity);
  if(toxic.length){
   const risk=markup.match(/<section class="panel risk-notice"[\s\S]*?<\/section>/)?.[0];
   assert.ok(risk,r.scientific+' missing risk display');
   assert.ok(markup.indexOf('class="panel risk-notice"')<markup.indexOf('aria-labelledby="how-h"'),r.scientific+' risk must precede feeding panel');
   for(const e of toxic){
    assert.ok(risk.includes(e.url));
    if(e.verification==='literature_lead_not_reverified')assert.ok(risk.includes(lang==='ko'?'원문 재확인 전':'original not rechecked'));
    if(e.verification==='full_text_verified')assert.ok(risk.includes(lang==='ko'?'원문 확인':'Checked in the original'));
   }
  }
 }
 for(const r of catalog.filter(r=>r.feeding_evidence.length&&!r.feeding_evidence.some(e=>observations.includes(e.type)))){
  const markup=render(lang,r.feeding_evidence);
  const decision=markup.slice(markup.indexOf('class="decisionwhy"'),markup.indexOf('class="evidencelink"'));
  assert.ok(decision.includes('class="decision-finding"'),r.scientific+' non-observation evidence not summarized');
  assert.ok(!decision.includes('No feeding or other evidence is currently linked'));
  assert.ok(!decision.includes('현재 연결된 섭식·급여 또는 기타 근거 자료가 없습니다'));
 }
}
// A community report must be labeled as such in the top summary, not as verified research.
s=render('en',[community]);
assert.ok(s.slice(s.indexOf('class="decisionwhy"'),s.indexOf('class="evidencelink"')).includes('not verified research'));
s=render('en',[wild]);
assert.ok(s.includes('Original source checked and reviewed'));
assert.ok(s.includes('No linked nutrient analysis'));
assert.ok(!s.includes('class="panel risk-notice"'));
console.log('PASS: real catalog nutrition, toxicity, research classification and bilingual summary.');

 // A source already checked for this taxon cannot also appear as an unreviewed lead.
 const reviewedDOI={...wild,url:'https://doi.org/10.1111/1749-4877.12965'};
 const duplicate={title:'Already reviewed source',url:'http://dx.doi.org/10.1111/1749-4877.12965?utm_source=example'};
 const distinct={title:'Separate unreviewed source',url:'https://doi.org/10.1111/1749-4877.55555'};
 const abstract={...captive,url:distinct.url};
 for(const lang of ['en','ko']){
  const result=render(lang,[reviewedDOI,{...reviewedDOI,type:'captive_feeding_record'},abstract],[],[duplicate,distinct]);
  assert.ok(!result.includes(duplicate.title),'checked DOI must not reappear as unreviewed');
  assert.ok(result.includes(distinct.title),'abstract-only source still needs review');
  assert.ok(result.includes(lang==='ko'?'추가 문헌 검색 결과 (1)':'Additional literature search results (1)'));
  assert.ok(result.includes(lang==='ko'?'추가 문헌 검색 후보 1건':'There are 1 additional literature search hits'));
  const only=render(lang,[reviewedDOI],[],[duplicate]);
  assert.ok(!only.includes('id="literature-leads-h"'),'empty candidate panel hidden');
 }
 console.log('PASS: checked DOI deduplicated, distinct/abstract-only leads retained, Korean and English counts agree.');

 // A peer-reviewed interview is neither a direct feeding observation nor a safety verdict.
 const interview={...wild,type:'local_ecological_knowledge',context:'interview',finding:{ko:'인터뷰 진술이며 직접 관찰 아님',en:'Interview testimony, not direct observation'},method:{ko:'주민 인터뷰',en:'Resident interviews'}};
 for(const lang of ['en','ko']){
  const markup=render(lang,[interview]);
  stat(markup,lang==='en'?'Wild and captive feeding records':'야생·사육 섭식 기록',lang==='en'?'0 records':'0건');
  stat(markup,lang==='en'?'Local interview reports':'현지 주민 인터뷰 보고',lang==='en'?'1 record':'1건');
  assert.ok(markup.includes(lang==='en'?'Original interview report checked (not direct observation)':'원문 확인 · 인터뷰 진술 (직접 관찰 아님)'));
  assert.ok(markup.includes(lang==='en'?'Feeding safety not established':'급여 안전성 미확정'));
  assert.ok(markup.includes(lang==='en'?'Interview reports checked in the original (not direct observations)':'원문 확인: 현지 주민 인터뷰 보고 (직접 관찰 아님)'));
 }
 console.log('PASS: local interview reports retain provenance and are excluded from wild/captive counts.');
