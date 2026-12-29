// Optional browser regression suite: npm install --no-save playwright, then node tests/browser-mobile.cjs.
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const root = path.resolve(__dirname, '../app/static');
const jobId = '0f8d2a4c-1111-4222-8333-944455556666';
const imageName = 'mobile_' + 'a'.repeat(32) + '.png';
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==', 'base64');
const controls = {models:[{node:'3',field:'ckpt_name',value:'base',options:['base','alternate']}],loras:[],samplers:[{node:'7',role:'base',values:{steps:30,cfg:7,sampler_name:'euler',scheduler:'normal'}}],captions:[],
 lora_options:[],upscale_options:[],sampler_options:['euler','dpmpp_2m'],scheduler_options:['normal'],can_add_lora:false,size:null,can_fit:true,can_crop:true,
 negative_prompt:{node:'4',default:'blurry'}, settings:[
  {node:'20',title:'Caption engine',class:'HiddenLanguageEngine',pinned:false,advanced:false,fields:[{name:'language_model',type:'combo',value:'qwen',options:['qwen','other']}]},
  {node:'21',title:'Advanced engine',class:'SpecialImageLoader',pinned:false,advanced:true,fields:[{name:'image_model_id',type:'combo',value:'image-a',options:['image-a','image-b']}]}
 ]};
const workflows = [{id:'edit.json',name:'Photo_Edit',runnable:true,image_inputs:1,takes_prompt:false,node_types:['LoadImage']},
 {id:'text.json',name:'Text_Image',runnable:true,image_inputs:0,takes_prompt:true,node_types:['KSampler']}];
const library = {id:jobId,workflow:'Photo Edit',prompt:'',created:1700000000,status:'success',
 params:{workflow_id:'edit.json',prompt:'',images:[imageName],seed:42,stage:'render'}};
const output = {status:'success',completed:true,errors:[],outputs:[{node:'9',kind:'image',filename:'result.png',preview:false,url:'/image.png?sig=ok'},
 {node:'9',kind:'image',filename:'second.png',preview:false,url:'/image.png?sig=second'}]};
(async () => {
 const server = http.createServer((req,res) => {
  const name = new URL(req.url,'http://localhost').pathname;
  if (name === '/image.png') { res.setHeader('Content-Type','image/png'); return res.end(png); }
  const file = path.join(root, name === '/' ? 'index.html' : name.slice(1));
  if (path.relative(root, file).startsWith('..') || !fs.existsSync(file)) {res.statusCode=404;return res.end();}
  res.setHeader('Content-Type', file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':file.endsWith('.html')?'text/html':'application/json');
  res.end(fs.readFileSync(file));
 });
 await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
 let browser;
 try { browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_EXECUTABLE_PATH || undefined, args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']}); }
 catch (error) {server.close();throw error;}
 try {
  const context = await browser.newContext({viewport:{width:412,height:915},isMobile:true,serviceWorkers:'block'});
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const errors = [], submissions = [];
  let reviewRequest = null, visionRequest = null;
  let presets = [], stage = 'render', stale = false, woke = false, delayValidation = false, fullUnavailable = false;
  let snippets = [], offline = false, held = [], streams = 0, bulk = [], moved = null;
  page.on('pageerror', error => errors.push(error.message));
  await context.route('**/image.png?*', route => fullUnavailable && !route.request().url().includes('thumb=1')
    ? route.abort('failed') : route.fulfill({contentType:'image/png',body:png}));
  await context.route('**/api/**', async route => {
   const req=route.request(), url=new URL(req.url()), p=url.pathname, method=req.method();
   let data;
   if (p === '/api/auth/check') data={authenticated:true};
   else if (p === '/api/health') data={devices:[]};
   else if (p === '/api/catalog') data={workflows,models:{checkpoints:[],loras:[],upscalers:[]}};
   else if (p === '/api/jobs/stream') { streams++; return route.fulfill({contentType:'text/event-stream',
     body:url.searchParams.get('ids').split(',').map(id=>'data: '+JSON.stringify({id,state:'done'})+'\n\n').join('')}); }
   else if (p === '/api/snippets' && method==='GET') data={items:snippets};
   else if (p === '/api/snippets' && method==='POST') {const b=req.postDataJSON();data={id:'00000000-0000-4000-8000-000000000001',...b};snippets=[data];}
   else if (p === '/api/jobs/check') data={issues:[]};
   else if (p === '/api/deferred' && method==='POST') {const b=req.postDataJSON();held=b.jobs.map((j,i)=>({id:String(i).padStart(32,'0'),workflow:'Text Image',prompt:j.prompt,created:1700000000,status:'waiting',error:null}));data={items:held,woke:b.wake};}
   else if (p === '/api/queue/jobs') data={running:[],pending:[{id:'r'.repeat(36),position:1,mine:false,workflow:'Started outside the app',prompt:''},{id:jobId,position:2,mine:true,workflow:'Text Image',prompt:'fox'}],held};
   else if (p === '/api/queue/'+jobId+'/next') {moved=true;data={moved:true,id:jobId};}
   else if (p === '/api/library/jobs/bulk') {bulk.push(req.postDataJSON());data={changed:1};}
   else if (p === '/api/library/jobs/'+jobId+'/favorite') {library.favorite=req.postDataJSON().favorite;data={favorite:library.favorite};}
   else if (/^\/api\/workflows\/.+\/validate$/.test(p)) { if (delayValidation) await new Promise(r=>setTimeout(r,150)); data={runnable:true,controls,caption_review:{supported:true},reading:[{label:'Prompt',text:'Your typed prompt goes into \'Your prompt\' (guessed).',level:'info'},{label:'Negative',text:'No single negative prompt text found.',level:'warn'}]}; }
   else if (p === '/api/presets' && method==='GET') data={items:presets};
   else if (p === '/api/presets' && method==='POST') {const body=req.postDataJSON();data={...body,id:'preset-1'};presets=[data];}
   else if (p === '/api/presets/preset-1/validate') data={valid:!stale,errors:stale?['Model was removed']:[],preset:presets[0]};
   else if (p === '/api/presets/preset-1' && method==='DELETE') {presets=[];data={deleted:true};}
   else if (p === '/api/library/jobs') data={items:[library],offset:0,total:1,has_more:false};
   else if (p === '/api/library/jobs/'+jobId) data=library;
   else if (p === '/api/jobs/outputs') data={[jobId]:output};
   else if (p === '/api/queue') data={queue_running:[],queue_pending:[]};
   else if (p === '/api/jobs/'+jobId+'/outputs') data=stage==='caption'?{...output,outputs:[
     {node:'mobile_review_positive',kind:'text',text:'original caption'},
     {node:'mobile_review_negative',kind:'text',text:'blur'}]}:output;
   else if (p === '/api/jobs/'+jobId+'/inputs/0') return route.fulfill({contentType:'image/png',body:png});
   else if (p === '/api/uploads') data={name:imageName};
   else if (p === '/api/jobs' && method==='POST') {
     if (offline) return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:{message:'ComfyUI is offline',offline:true,can_hold:true}})});
     const body=req.postDataJSON();submissions.push(body);stage=body.stage;data={prompt_id:jobId};}
   else if (p === '/api/adviser/config' && method==='GET') data={provider:'ollama',base_url:'http://pc:11434',model:'local',has_key:false};
   else if (p === '/api/adviser/models') data={models:['local','qwen3-vl:8b','gpt-oss:20b']};
   else if (p === '/api/recipes') data={recipes:[],last_result:{ok:true}};
   else if (p === '/api/adviser/config' && method==='PUT') data={provider:'ollama',base_url:'http://pc:11434',model:'local',has_key:false,connected:true};
   else if (p === '/api/adviser/status') data={search_configured:true,ai_configured:true,provider:'ollama',model:'local',vision_configured:true,vision_model:'vl'};
   else if (p === '/api/jobs/'+jobId+'/vision-review') {visionRequest=req.postDataJSON();data={summary:'A sharp portrait',prompt_match:'partial',issues:[{problem:'Extra finger',fix:'Add bad hands to the negative'}],prompt_additions:'detailed hands',negative_additions:'bad hands',steps:30,cfg:null,provider:'ollama',model:'vl'};}
   else if (p === '/api/adviser/reviews' && method==='POST') {reviewRequest=req.postDataJSON();data={id:'review'};}
   else if (p === '/api/adviser/reviews/review/apply') data={token:'approved',expires:Date.now()/1000+600,seeds:reviewRequest.seeds,sampling:{'7':{steps:25}},size:null};
   else if (p === '/api/adviser/reviews/review') data={status:method==='DELETE'?'cancelled':'done',ai_called:true,ai_provider:'ollama',ai_model:'local',ai_summary:'AI assessed current settings',cards:[],notes:[],proposals:[{id:'0',label:'Steps',changes:[{current:30,value:25}],reason:'Published range',evidence:[{quote:'Steps: 25'}]}]};
   else if (p === '/api/comfy/wake') {if(method==='POST')woke=true; data=method==='POST'?{sent:true}:{enabled:true,cooldown:0};}
   else throw Error('Unhandled mock endpoint '+method+' '+p);
   return route.fulfill({contentType:'application/json',body:JSON.stringify(data)});
  });
  await page.goto('http://127.0.0.1:'+server.address().port);
  await page.locator('nav [data-tab=settings]').click();
  await page.locator('#token').fill('test-token');await page.locator('#connect').click();
  await page.locator('#workflows .wf').first().click();
  await page.waitForFunction(()=>document.querySelector('#review-before').disabled===false);
  delayValidation = true;
  assert.equal(await page.evaluate(async()=>{const wf=catalog.workflows[0];const loading=selectWorkflow(wf);await refresh();await loading;return controlsReady;}),true);
  assert.equal(await page.locator('#reading li').count(),2);assert.equal(await page.locator('#reading-summary').textContent(),'1 thing to check');assert.equal(await page.locator('#reading-box').evaluate(e=>e.open),true);
  delayValidation = false;
  assert.equal(await page.getByRole('button', {name:'Essentials'}).getAttribute('aria-pressed'), 'true');
  assert.equal(await page.evaluate(async () => {
    const originalApi = api, originalPrepare = prepareImage;
    const replies = [];
    api = () => new Promise(resolve => replies.push(resolve));
    prepareImage = async file => file;
    try {
      const first = pickImage(0, new File(['a'], 'a.png', {type:'image/png'}));
      const second = pickImage(0, new File(['b'], 'b.png', {type:'image/png'}));
      await Promise.resolve();
      replies[1]({name:'new.png'}); await second;
      replies[0]({name:'old.png'}); await first;
      return slots[0].name;
    } finally { api = originalApi; prepareImage = originalPrepare; slots[0].name = null; renderSlots(); }
  }), 'new.png');
  assert.equal(await page.getByLabel('Image model (checkpoint)', {exact:true}).isVisible(), true);
  await page.getByLabel('Filter Image model (checkpoint)').fill('alternate');
  assert.match(await page.locator('#controls').textContent(), /1 matching options/);
  await page.getByLabel('Filter Image model (checkpoint)').fill('');
  assert.equal(await page.locator('[data-node="20"]').isVisible(), false);
  await page.getByRole('button', {name:'All settings'}).click();
  assert.equal(await page.locator('[data-node="20"]').count(), 1);
  await page.locator('#controls > details.node-settings > summary').click();
  await page.locator('[data-node="20"] > summary').click();
  assert.equal(await page.locator('[data-node="20"]').evaluate(e => e.open), true);
  await page.getByRole('button', {name:'Essentials'}).click();
  // Searching must find underlying node and field names, including folded advanced groups.
  await page.locator('#controls-search').fill('HiddenLanguageEngine');
  assert.equal(await page.locator('[data-node="20"]').isVisible(), true);
  await page.locator('#controls-search').fill('image_model_id');
  assert.equal(await page.locator('[data-node="21"]').isVisible(), true);
  await page.evaluate(() => { window.searchSubmitCount = 0; document.querySelector('#form').addEventListener('submit', () => window.searchSubmitCount++); });
  await page.locator('#controls-search').press('Enter');
  await page.locator('#controls-search').press('Control+Enter');
  assert.equal(await page.evaluate(() => window.searchSubmitCount), 0);
  assert.equal(submissions.length, 0);
  await page.locator('#controls-search').fill('nothing matches this');
  assert.equal(await page.locator('#controls-empty').isVisible(), true);
  await page.locator('#controls-search').fill('');
  assert.equal(await page.locator('[data-node="20"]').evaluate(e => e.open), true);
  console.log('PASS settings search and Enter key');
  // Custom loader, LLM connection and custom sampler nodes: the pickers come first and leave the Other list.
  await page.evaluate(() => {
    window.savedControls0 = controls; window.savedChoices0 = choices;
    controls = {...controls, models: [], samplers: [], settings: [
      {node:'30',title:'VLM Connection',class:'LlamaSwapConnection',advanced:true,fields:[{name:'model',type:'combo',role:'llm_model',value:'joycaption',options:['joycaption','qwen3-vl']}]},
      {node:'31',title:'Wrapper loader',class:'WrapperLoader',fields:[{name:'model',type:'combo',role:'image_model',value:'x/a.safetensors',options:['x/a.safetensors','x/b.safetensors']},{name:'precision',type:'combo',value:'fp16',options:['fp16','bf16']}]},
      {node:'32',title:'Pack sampler',class:'PackSampler',fields:[{name:'steps',type:'int',role:'sampling',value:20,min:1,max:100}]}]};
    choices = {...choices, models: {}, sampling: {}, settings: MobileTools.restoreSettings(controls.settings, {})};
    controlsFilter = 'essential'; renderControls();
  });
  await page.getByLabel('LLM model · VLM Connection',{exact:true}).selectOption('qwen3-vl');
  await page.getByLabel('Image model · Wrapper loader',{exact:true}).selectOption('x/b.safetensors');
  assert.deepEqual(await page.evaluate(()=>controlsPayload(choices).settings),{'30':{model:'qwen3-vl'},'31':{model:'x/b.safetensors'}});
  assert.match(await page.locator('#controls-summary').textContent(), /^b · LLM qwen3-vl/);
  assert.equal(await page.getByRole('button',{name:'Other (1)'}).count(),1);
  assert.equal(await page.locator('.size-box').evaluate(e=>e.open),false);
  if (process.env.SHOT) await page.locator('#controls-box').screenshot({path:process.env.SHOT});
  await page.getByRole('button',{name:'Sampler',exact:true}).click();
  assert.equal(await page.getByLabel('Steps',{exact:true}).isVisible(),true);
  await page.getByRole('button',{name:'Caption & LLM'}).click();
  assert.equal(await page.getByLabel('LLM model · VLM Connection',{exact:true}).isVisible(),true);
  await page.locator('#controls-search').fill('LLM');
  assert.equal(await page.getByLabel('LLM model · VLM Connection',{exact:true}).isVisible(),true);
  assert.equal(await page.getByLabel('Image model · Wrapper loader',{exact:true}).isVisible(),false);
  await page.locator('#controls-search').fill('');
  // Power LoRA Loader rows: a checkpoint picker plus one LoRA picker per row; picking a file turns an off row on.
  await page.evaluate(() => {
    const files = ['SDXL/detail.safetensors','SDXL/style.safetensors'];
    controls = {...controls, settings: [], lora_options: files, can_add_lora: true, models: [{node:'1',field:'ckpt_name',value:'SDXL/a.safetensors',options:['SDXL/a.safetensors','SDXL/b.safetensors']}],
      loras: [{node:'2@lora_1',value:files[0],strength:0.8,row:{}},{node:'2@lora_3',value:files[1],strength:0.6,on:false,row:{}}]};
    choices = {...choices, extra: [], settings: {}, models: {'1':'SDXL/a.safetensors'}, loras: Object.fromEntries(controls.loras.map(l=>[l.node,{name:l.value,strength:l.strength,on:l.on!==false}]))};
    controlsFilter = 'essential'; renderControls();
  });
  assert.equal(await page.getByLabel('Image model (checkpoint)',{exact:true}).isVisible(),true);
  assert.equal(await page.getByLabel('LoRA',{exact:true}).count(),2);
  assert.doesNotMatch(await page.locator('#controls').textContent(), /null/);
  assert.deepEqual(await page.evaluate(()=>controlsPayload(choices).loras || {}),{});
  if (process.env.SHOT) await page.locator('#controls-box').screenshot({path:process.env.SHOT.replace('.png','-lora.png')});
  await page.getByLabel('LoRA',{exact:true}).nth(1).selectOption('SDXL/detail.safetensors');
  assert.deepEqual(Object.keys(await page.evaluate(()=>controlsPayload(choices).loras)),['2@lora_3']);
  assert.equal(await page.evaluate(()=>choices.loras['2@lora_3'].on),true);
  // Two model loaders, a bypassed empty loader and an empty Power Lora Loader: each is visible and usable.
  await page.evaluate(() => {
    const files = ['Wan/move_high_noise.safetensors','Wan/move_low_noise.safetensors','SDXL/style.safetensors'];
    const model = (node,title,value) => ({node,title,field:'unet_name',value,options:[value]});
    controls = {...controls, lora_options: files, can_add_lora: false, families: {'Wan/h.safetensors':'Wan','Wan/l.safetensors':'Wan',[files[0]]:'Wan',[files[1]]:'Wan',[files[2]]:'SDXL'},
      models: [model('1','High','Wan/h.safetensors'), model('2','Low','Wan/l.safetensors')],
      lora_targets: [{node:'1',title:'High',value:'Wan/h.safetensors'},{node:'2',title:'Low',value:'Wan/l.safetensors'}],
      lora_notes: [{title:'My power loader',text:'has no LoRAs in it yet'}],
      loras: [{node:'5',title:'Optional LoRA',value:'None',strength:0,on:false,bypassed:true}]};
    choices = {...choices, extra: [], models: {'1':'Wan/h.safetensors','2':'Wan/l.safetensors'}, loras: {'5':{name:'None',strength:0,on:false}}};
    renderControls();
  });
  await page.getByRole('button',{name:'LoRAs',exact:true}).click();
  assert.equal(await page.getByLabel('Image model (diffusion) · High',{exact:true}).isVisible(),false);
  assert.match(await page.locator('#controls').textContent(), /My power loader.* has no LoRAs in it yet/);
  assert.doesNotMatch(await page.locator('#controls').textContent(), /null|undefined/);
  assert.deepEqual(await page.evaluate(()=>controlsPayload(choices).loras),{});
  await page.getByRole('button',{name:'+ Add another LoRA'}).click();
  const extra = page.getByLabel('Extra LoRA 1',{exact:true});
  await extra.selectOption('Wan/move_low_noise.safetensors');
  assert.deepEqual(await page.evaluate(()=>controlsPayload(choices).extra_loras),[{name:'Wan/move_low_noise.safetensors',strength:1,target:'2'}]);
  await page.getByLabel('Model for extra LoRA 1',{exact:true}).selectOption('1');
  assert.equal(await page.evaluate(()=>choices.extra[0].target),'1');
  assert.equal(await extra.locator('option[value="SDXL/style.safetensors"]').count(),0);
  await page.getByLabel('Show all LoRAs (1 made for other models)').check();
  assert.equal(await extra.locator('option[value="SDXL/style.safetensors"]').count(),1);
  await page.getByLabel('LoRA · Optional LoRA',{exact:true}).selectOption('Wan/move_high_noise.safetensors');
  assert.deepEqual(await page.evaluate(()=>controlsPayload(choices).loras),{'5':{name:'Wan/move_high_noise.safetensors',strength:1}});
  if (process.env.SHOT) await page.locator('#controls-box').screenshot({path:process.env.SHOT.replace('.png','-targets.png')});
  await page.evaluate(() => { showAllLoras = false; controls = savedControls0; choices = savedChoices0; controlsFilter = 'essential'; saveControls(); renderControls(); });
  console.log('PASS model pickers on custom nodes');
  controls.settings = [];
  await page.evaluate(() => { controls.settings = []; renderControls(); });
  // A workflow that sets its own render size still offers phone wallpapers, fitted after rendering.
  await page.locator('#controls .size-box > summary').click();
  await page.getByRole('button',{name:'Galaxy S+ / Ultra (1440×3120)'}).click();
  assert.deepEqual(await page.evaluate(()=>controlsPayload(choices).fit),{width:1440,height:3120});
  await page.getByRole('button',{name:'Any Pixel (20:9)'}).click();
  assert.deepEqual(await page.evaluate(()=>controlsPayload(choices).fit),{aspect:[9,20]});
  assert.equal(await page.locator('#controls').getByRole('button',{name:'🎞️ Cinematic-ready'}).isVisible(),true);
  await page.getByRole('button',{name:'Workflow size'}).click();
  assert.equal(await page.evaluate(()=>'fit' in controlsPayload(choices)),false);
  await page.locator('#adviser-box > summary').click();
  await page.locator('#adviser-config > summary').click();
  await page.waitForFunction(()=>document.querySelector('#ai-model').value==='local');
  await page.locator('#ai-load-models').click();
  await page.waitForFunction(()=>document.querySelector('#ai-connection-status').textContent.includes('models available'));
  assert.equal(await page.locator('#ai-model-pick option').count(),4);assert.equal(await page.locator('#ai-model-pick').inputValue(),'local');
  await page.locator('#ai-vision-pick').selectOption('qwen3-vl:8b');assert.equal(await page.locator('#ai-vision-model').inputValue(),'qwen3-vl:8b');
  await page.locator('#ai-test-save').click();
  await page.waitForFunction(()=>document.querySelector('#ai-connection-status').textContent.includes('Connected and saved'));
  await page.locator('#named-presets summary').click();
  await page.locator('#preset-name').fill('Shared portrait');await page.locator('#preset-save').click();
  await page.waitForFunction(()=>document.querySelector('#preset-status').textContent.includes('Preset saved'));
  assert.equal(presets[0].job.models['3'],'base');assert.equal('images' in presets[0].job,false);
  stale=true;await page.locator('#preset-load').click();
  await page.waitForFunction(()=>document.querySelector('#preset-status').textContent.includes('Model was removed'));
  stale=false;
  presets[0] = {...presets[0], job:{...presets[0].job,models:{'3':'alternate'}},choices:{...presets[0].choices,models:{'3':'alternate'}}};
  await page.locator('#preset-load').click();
  await page.waitForFunction(()=>document.querySelector('#preset-status').textContent.startsWith('Loaded'));
  assert.equal(await page.evaluate(()=>choices.models['3']), 'alternate');
  await page.locator('#slots input[type=file]').setInputFiles({name:'input.png',mimeType:'image/png',buffer:png});
  await page.waitForFunction(()=>document.querySelector('#slots').textContent.includes('Ready'));
  await page.locator('#review-before').check();await page.locator('#generate').click();
  await page.locator('[aria-label="Approved positive caption"]').waitFor();
  assert.equal(submissions.length,1);assert.equal(submissions[0].stage,'caption');
  await page.locator('[aria-label="Approved positive caption"]').fill('edited portrait');
  // Close the existing caption card to let a new render with the same mock ID create its own card.
  const editor = page.locator('.caption-editor');
  await editor.getByRole('button',{name:'Review settings with this caption'}).click();
  await page.getByRole('button',{name:'Apply selected to settings'}).waitFor();
  // The Apply button must be tappable, not hidden behind the sticky Generate bar.
  const tappable = async () => page.getByRole('button',{name:'Apply selected to settings'}).evaluate(b => {
    b.scrollIntoView({block:'end'}); const r=b.getBoundingClientRect();
    return document.elementFromPoint(r.left+r.width/2, r.top+r.height/2) === b; });
  assert.equal(await tappable(), true);
  assert.equal(submissions.length,1);assert.equal(reviewRequest.job.review.positive,'edited portrait');
  await page.getByRole('button',{name:'Apply selected to settings'}).click();
  await page.waitForFunction(()=>document.querySelector('#adviser-status').textContent.includes('Selected changes applied'));
  assert.equal(submissions.length,1);
  await Promise.all([page.waitForResponse(r => new URL(r.url()).pathname === '/api/jobs' && r.request().method() === 'POST'), page.locator('#generate').click()]);

  assert.equal(submissions[1].review.positive,'edited portrait');assert.equal(submissions[1].stage,'render');
  assert.equal(submissions[1].sampling['7'].steps,25);assert.equal(submissions[1].adviser_token,'approved');
  assert.equal(submissions[1].negative_prompt,'blurry');assert.equal(reviewRequest.job.negative_prompt,submissions[1].negative_prompt);
  await page.locator('nav [data-tab=gallery]').click();
  await page.locator('#gallery .card').first().click();
  await page.locator('#image-viewer').waitFor({state:'visible'});
  assert.equal(await page.locator('nav [data-tab=gallery]').getAttribute('aria-current'), 'page');
  await page.waitForFunction(()=>document.querySelector('#viewer-after').getAttribute('src')==='/image.png?sig=ok');
  await page.locator('#vision-review > summary').click();
  assert.match(await page.locator('#vision-note').textContent(),/vl on your own PC/);
  await page.locator('#vision-start').click();
  await page.waitForFunction(()=>document.querySelector('#vision-results').textContent.includes('Extra finger'));
  assert.equal(visionRequest.filename,'result.png');
  assert.match(await page.locator('#vision-results').textContent(),/Partly matches the prompt.*Add to prompt: detailed hands/s);
  // The job's negative prompt can be extended; it has no sampler details, so no steps/CFG fix is offered.
  assert.match(await page.locator('#vision-results').textContent(),/Add to negative prompt: bad hands/);
  assert.doesNotMatch(await page.locator('#vision-results').textContent(),/Steps \d/);
  const queuedBefore = submissions.length;
  await page.getByRole('button',{name:'↻ Run again with fixes'}).click();
  await page.locator('#image-viewer').waitFor({state:'hidden'});
  assert.equal(submissions.length,queuedBefore+1);
  assert.equal(submissions.at(-1).caption_suffix,'detailed hands');assert.equal(submissions.at(-1).seed,42);
  assert.equal(submissions.at(-1).negative_prompt,'blurry, bad hands');
  await page.locator('nav [data-tab=gallery]').click();
  await page.locator('#gallery .card').first().click();
  await page.locator('#image-viewer').waitFor({state:'visible'});
  await page.locator('#viewer-close').click();
  // The result card's shortcut opens the viewer and starts the review straight away.
  visionRequest=null;
  await page.evaluate(([id])=>document.querySelector('#gallery').prepend(el('figure',{class:'result'},visionButton({id,workflow:'Photo Edit'},{kind:'image',filename:'second.png',subfolder:'',type:'output',url:'/image.png?sig=second'}))),[jobId]);
  await page.locator('figure.result button:has-text("AI review")').click();
  await page.waitForFunction(()=>document.querySelector('#vision-results').textContent.includes('Extra finger'));
  assert.equal(visionRequest.filename,'second.png');
  await page.locator('#viewer-close').click();
  await page.locator('#gallery .card').first().click();
  await page.locator('#image-viewer').waitFor({state:'visible'});
  await page.locator('#photo-details summary').click();
  assert.match(await page.locator('#photo-metadata').textContent(), /Photo Edit/);
  assert.match(await page.locator('#photo-metadata').textContent(), /42/);
  assert.equal(await page.locator('#viewer-actions a[download]').getAttribute('download'), 'result.png');
  const bounds = await page.locator('#image-viewer').boundingBox();
  assert.equal(Math.round(bounds.width), 412);
  assert.equal(Math.round(bounds.height), 915);
  assert.equal(await page.locator('#viewer-previous').isDisabled(), true);
  await page.locator('#viewer-next').click();
  assert.match(await page.locator('#photo-metadata').textContent(), /second.png/);
  assert.equal(await page.locator('#viewer-after').getAttribute('src'), '/image.png?sig=second');
  await page.locator('#viewer-previous').click();
  await page.locator('#photo-details summary').click();
  await page.locator('#viewer-compare').click();
  await page.waitForFunction(()=>!document.querySelector('#compare-range').classList.contains('hide'));
  await page.locator('#compare-range').fill('25');await page.locator('#compare-range').dispatchEvent('input');
  assert.match(await page.locator('#viewer-after-wrap').getAttribute('style'),/75%/);
  await page.locator('#viewer-zoom').fill('2');await page.locator('#viewer-zoom').dispatchEvent('input');
  assert.match(await page.locator('#viewer-stage').getAttribute('style'),/200%/);
  if (process.env.QA_SCREENSHOT) await page.screenshot({path:process.env.QA_SCREENSHOT});
  await page.locator('#viewer-close').click();
  await page.locator('nav [data-tab=settings]').click();await page.locator('#wake-pc').click();
  await page.waitForFunction(()=>document.querySelector('#wake-status').textContent==='ComfyUI is online.');assert.equal(woke,true);
  assert.ok(streams > 0, 'job cards follow the progress stream');

  // Snippets and wildcards: every run gets its own pick, and nothing unexpanded reaches the NAS.
  await page.locator('nav [data-tab=create]').click();
  await page.locator('#workflows .wf', {hasText:'Text Image'}).click();
  await page.waitForFunction(()=>controlsReady && !document.querySelector('#prompt-box').classList.contains('hide'));
  await page.locator('#snippets-box > summary').click();
  await page.locator('#snippet-name').fill('colors');await page.locator('#snippet-text').fill('crimson\nteal');
  await page.locator('#snippet-save').click();
  await page.locator('#snippet-chips .chip').waitFor();
  await page.locator('#prompt').fill('a {small|large} fox,');
  await page.locator('#snippet-chips .chip').click();
  assert.equal(await page.locator('#prompt').inputValue(), 'a {small|large} fox, __colors__');
  assert.match(await page.locator('#wildcard-hint').textContent(), /^Wildcards: .*a (small|large) fox, (crimson|teal)/);
  await page.locator('#runs').selectOption('2');
  const before = submissions.length;
  await page.locator('#generate').click();
  for (let i = 0; i < 100 && submissions.length < before + 2; i++) await page.waitForTimeout(100);
  const runs = submissions.slice(before);
  assert.equal(runs.length, 2);
  for (const r of runs) assert.match(r.prompt, /^a (small|large) fox, (crimson|teal)$/);

  // ComfyUI PC offline: Generate offers to hold the runs on the NAS, then the Queue tab shows them.
  offline = true;
  await page.locator('#generate').click();
  await page.locator('#hold-dialog').waitFor({state:'visible'});
  assert.match(await page.locator('#hold-text').textContent(), /these 2 jobs/);
  await page.locator('#hold-dialog button[value=hold]').click();
  await page.waitForFunction(()=>document.querySelector('#toast').textContent.startsWith('Held 2 jobs'));
  assert.equal(held.length, 2);
  offline = false;
  await page.locator('nav [data-tab=queue]').click();
  await page.locator('#queue-held .queue-row').first().waitFor();
  assert.equal(await page.locator('#queue-held .queue-row').count(), 2);
  assert.match(await page.locator('#queue-pending').textContent(), /Started outside the app/);
  await page.locator('#queue-pending').getByRole('button',{name:'Run next'}).click();
  await page.waitForFunction(()=>document.querySelector('#toast').textContent.includes('Moved to the front'));
  assert.equal(moved, true);

  // Gallery: favorite in the viewer, bulk actions, and a result reused as the next job's input.
  await page.locator('nav [data-tab=gallery]').click();
  await page.locator('#gallery .card').first().click();
  await page.locator('#viewer-favorite').click();
  await page.waitForFunction(()=>document.querySelector('#viewer-favorite').getAttribute('aria-pressed')==='true');
  assert.equal(library.favorite, true);
  await page.locator('#viewer-actions').getByRole('button',{name:'Use as input'}).click();
  await page.waitForFunction(()=>!document.querySelector('#shared-banner').classList.contains('hide'));
  assert.equal(await page.locator('#shared-title').textContent(), 'Result ready to use as input');
  await page.locator('#workflows .wf', {hasText:'Photo Edit'}).click();
  await page.waitForFunction(()=>document.querySelector('#slots').textContent.includes('Ready'));
  await page.locator('nav [data-tab=gallery]').click();
  await page.locator('#gallery .card .fav').first().waitFor();
  await page.locator('#gallery-select').click();
  await page.locator('#gallery .card').first().click();
  assert.equal(await page.locator('#bulk-count').textContent(), '1 selected');
  await page.locator('#bulk-favorite').click();
  await page.waitForFunction(()=>document.querySelector('#toast').textContent.includes('removed from favorites'));
  assert.deepEqual(bulk[0], {ids:[jobId], action:'unfavorite'});
  await page.locator('#gallery-select').click();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.deepEqual(errors,[]);
  // A second phone has no local history but must recover NAS jobs.
  const second = await context.newPage();await second.goto('http://127.0.0.1:'+server.address().port);
  await second.evaluate(()=>localStorage.removeItem('image-studio-mobile:jobs:v1'));await second.reload();
  await second.locator('nav [data-tab=gallery]').click();await second.locator('#gallery .card').first().waitFor();
  fullUnavailable = true;
  await second.locator('#gallery .card').first().click();
  await second.waitForFunction(()=>document.querySelector('#viewer-status').textContent.includes('Full-size file unavailable'));
  await second.waitForFunction(()=>document.querySelector('#viewer-after').getAttribute('src').includes('thumb=1'));
  assert.match(await second.locator('#photo-metadata').textContent(), /Photo Edit/);
  await second.locator('#viewer-close').click();
  fullUnavailable = false;
  await page.locator('nav [data-tab=settings]').click();
  await page.locator('#forget').click();
  assert.equal(await page.locator('#jobs').textContent(),'');
  console.log('PASS mobile presets, stale preset, caption edit/render, NAS gallery, compare/zoom, wake, progress stream, wildcards, hold on NAS, queue, favorites, use as input, logout, layout');
 } finally {await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(error=>{console.error(error);process.exitCode=1;});
