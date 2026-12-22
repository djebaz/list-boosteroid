// Offline regression checks executing the real viewer logic with a minimal DOM.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../src-py/html-template/viewer.js'),'utf8');
const marker="$('catalogueNotice').textContent=";
assert.equal(source.split(marker).length,2);
const prefix=source.split(marker)[0];
const fields=['boosteroid_id','title','steam_member','game_group_id','release_date','metacritic_score','price_current','price_original','discount_percent','recommendations_count','dlc_count','content_type','boosteroid_collection','boosteroid_genres','steam_genres','steam_tags','steam_categories','content_warnings','age_rating','availability','is_free','coming_soon','controller_support','single_player','multiplayer','coop','pvp','local_multiplayer','online_multiplayer','split_screen','developer','publisher','short_description','long_description','store_url','cover_image','currency'];
function fixtureRow(id,title,group,steam,url,price,genre,controller){
 const row=Object.fromEntries(fields.map(k=>[k,'']));
 Object.assign(row,{boosteroid_id:String(id),title,game_group_id:group,steam_member:steam,store_url:url,price_current:price,currency:price?'EUR':'',boosteroid_genres:genre,controller_support:controller,is_free:price?'false':'',boosteroid_collection:'Catalogue'});
 return fields.map(k=>row[k]);
}
const payload={version:2,preview:false,fields,rows:[
 fixtureRow(1,'Example 2','alpha',true,'https://store.steampowered.com/app/10/','9.99','Action','full'),
 fixtureRow(8,'Example 2 (Epic)','alpha',false,'https://store.epicgames.com/p/example-2','4.99','Action','unknown'),
 fixtureRow(9,'Example 2 (Xbox)','alpha',false,'','','RPG','unknown'),
 fixtureRow(5,'Other Game','',true,'https://store.steampowered.com/app/11/','7.99','Action','full'),
 fixtureRow(4,'Example 2 GOTY','',false,'https://store.epicgames.com/p/example-2-goty','','RPG','unknown'),
]};
function load(payload,preferences=null){
 const element={textContent:JSON.stringify(payload)};
 const context=vm.createContext({document:{getElementById:()=>element},localStorage:{getItem:()=>preferences===null?null:JSON.stringify(preferences)},URL,Intl,console});
 vm.runInContext(prefix+'\nthis.viewer={data,state,filtered,collapseGames,gameKey,groupMembers,groupStoreLinks,computeFacetCounts,card,table,displayPrice,relatedEntries,changeViewMode,pageSizes,demoSizes,storeCounts,storeFilterMarkup,setStoreSelected,flags,status,cardWarnings,tableWarnings,tableAge,availabilityBadge,warn,warningCategories,warningImportance,warningOrder,warningRules,listingWarnings,warningScore,warningAgePoints,warningScoreDetail,steamDescriptors,warningSymbol,warningClass,pillClass,activeFilterChip,activeStoreChip,descriptionRuns,detailMarkup(g){renderDetail(g);return $("detailBody").innerHTML;}};',context);
 return context.viewer;
}
const defaults={cards:50,compact:100,table:200,dense:400,prices:50};
for(const [mode,size] of Object.entries(defaults)){
 const fresh=load(payload,{mode});
 assert.equal(fresh.state.size,size);
 const oldAutomatic=load(payload,{mode,size:24,manualSize:false});
 assert.equal(oldAutomatic.state.size,size);
 assert.ok(fresh.pageSizes.includes(size));
}
const auto=load(payload);
assert.equal(auto.state.size,50);
for(const [mode,size] of Object.entries(defaults)){
 auto.changeViewMode(mode);
 assert.equal(auto.state.size,size);
}
const manual=load(payload,{mode:'dense',size:48,manualSize:true});
assert.equal(manual.state.size,48);
manual.state.page=3;
assert.ok(manual.changeViewMode('table'));
assert.equal(manual.state.size,48);
assert.equal(manual.state.page,1);
// A visible result can sit well below the top of a large default page.
const pagedPayload={...payload,rows:Array.from({length:505},(_,i)=>
 fixtureRow(i+1,'Page game '+(i+1),'',true,'https://store.steampowered.com/app/'+(1000+i)+'/','9.99','Action','full'))};
const paging=load(pagedPayload,{mode:'dense'});
const ordered=paging.filtered();
paging.state.page=2;
assert.ok(paging.changeViewMode('prices',ordered[435].id));
assert.equal(paging.state.page,9);
assert.equal(paging.state.size,50);
assert.ok(paging.changeViewMode('table',-1)); // Unavailable anchor: retain the previous result position.
assert.equal(paging.state.page,3);
const manualPaging=load(pagedPayload,{mode:'table',size:24,manualSize:true,sort:'name',dir:1});
manualPaging.state.page=4;
const manualAnchor=manualPaging.filtered()[80].id;
assert.ok(manualPaging.changeViewMode('prices',manualAnchor));
assert.equal(manualPaging.state.size,24);
assert.equal(manualPaging.state.page,4);
assert.equal(manualPaging.state.sort,'name');
assert.equal(manualPaging.state.dir,1);
const preview=load({...payload,preview:true});
assert.equal(preview.state.size,4);
preview.changeViewMode('dense');
assert.equal(preview.state.size,10);
const template=fs.readFileSync(path.join(__dirname,'../src-py/html-template/template.html'),'utf8');
for(const size of Object.values(defaults))assert.ok(template.includes('<option value="'+size+'">'+size+'</option>'));
assert.match(template,/id="storeToggle"/);assert.match(template,/id="storeChoices"/);assert.doesNotMatch(template,/id="dataset"/);
const v=load(payload);
const rich='@boosteroid-description-v1\n<major>Features</major>\n\n<bold>Strong</bold> <italic>Italic</italic> <bold-italic>Both</bold-italic>\n<minor>More</minor>\n1. Item &amp; text &lt;script&gt; &amp;lt;';
assert.equal(v.descriptionRuns(rich),'Features\n\nStrong Italic Both\nMore\n1. Item & text <script> &lt;');
assert.match(v.descriptionRuns(rich,true),/<span class="description-heading description-heading-major" role="heading" aria-level="4">Features<\/span>/);
assert.match(v.descriptionRuns(rich,true),/<strong>Strong<\/strong> <em>Italic<\/em> <strong><em>Both<\/em><\/strong>/);
assert.match(v.descriptionRuns(rich,true),/<span class="description-heading description-heading-minor" role="heading" aria-level="5">More<\/span>/);
assert.match(v.descriptionRuns(rich,true),/1\. Item &amp; text &lt;script&gt; &amp;lt;/);
assert.equal(v.descriptionRuns('Legacy <b>text</b>\n• Item',true),'Legacy &lt;b&gt;text&lt;/b&gt;\n• Item');
assert.equal(v.descriptionRuns('@boosteroid-description-v1\n<bold onclick="x">bad</bold><img src=x>',true),'&lt;bold onclick=&quot;x&quot;&gt;bad&lt;/bold&gt;&lt;img src=x&gt;');
const richSearch=load({...payload,rows:payload.rows.map((row,i)=>i===0?row.map((value,j)=>fields[j]==='long_description'?rich:value):row)});
assert.ok(richSearch.data[0].search.some(segment=>segment.includes('strong italic both')));
assert.ok(richSearch.data[0].search.every(segment=>!segment.includes('boosteroid-description-v1')&&!segment.includes('<major>')));

const missingRow=v.data.find(g=>g.id===9);
assert.equal(v.displayPrice(missingRow),'');
assert.equal(v.cardWarnings(missingRow,3),'');
assert.equal(v.tableWarnings(missingRow),'');
assert.doesNotMatch(v.flags(missingRow),/feature unknown/);
assert.match(v.flags(missingRow,true),/feature unknown/);
assert.doesNotMatch(v.status(missingRow),/Unknown|Release \?/);
assert.match(v.status(missingRow,true),/Unknown/);
const offerFixture={...missingRow,type:'game',collection:'Install',availability:'Offer available',soon:false};
assert.match(v.availabilityBadge(offerFixture),/availability-yes[^>]*data-filter="availability"[^>]*data-value="Offer available"/);
assert.match(v.availabilityBadge({...offerFixture,availability:'delisted'}),/availability-no/);
assert.match(v.availabilityBadge({...offerFixture,availability:'coming_soon'}),/availability-pending/);
assert.equal(v.availabilityBadge({...offerFixture,availability:'unknown_not_steam'}),'');
assert.match(v.availabilityBadge({...offerFixture,availability:'unknown_not_steam',soon:true}),/data-filter="soon" data-value="true"/);
assert.doesNotMatch(v.status(offerFixture),/data-filter="(?:type|collection)"/);
assert.match(v.status(offerFixture,true),/data-filter="type"/);
assert.match(v.status(offerFixture,true),/data-filter="collection"/);
const lowWarning={...offerFixture,warnings:['Language','Discrimination'],warningText:['Strong language','Discrimination']};
assert.equal(v.cardWarnings(lowWarning,6),'');
assert.equal(v.tableWarnings(lowWarning),'');
assert.match(v.warn(lowWarning,true),/data-value="Language"/);
assert.match(v.warn(lowWarning,true),/data-value="Discrimination"/);
for(const mode of ['cards','compact','table','dense']){
 v.state.mode=mode;
 const markup=mode==='cards'||mode==='compact'?v.card(lowWarning):v.table([lowWarning]);
 assert.doesNotMatch(markup,/class="col-(?:type|collection)"|data-filter="(?:type|collection)"|data-value="(?:Language|Discrimination)"/);
 if(mode==='compact')assert.doesNotMatch(markup,/availability-icon/);
 else assert.match(markup,/availability-icon/);
 if(mode==='table'||mode==='dense')assert.match(markup,/scope="col" aria-label="Offer availability"[^>]*>Avail\.<\/th>/);
}
const mixedWarning={...lowWarning,warnings:['Language','Discrimination','Violence','Nudity']};
assert.doesNotMatch(v.cardWarnings(mixedWarning,2),/more-pill|data-value="(?:Language|Discrimination)"/);
assert.match(v.cardWarnings(mixedWarning,2),/warning-intimate/);
assert.match(v.tableWarnings(mixedWarning),/data-value="Violence"/);
for(const mode of ['cards','compact','table','dense']){
 v.state.mode=mode;
 const markup=mode==='cards'||mode==='compact'?v.card(missingRow):v.table([missingRow]);
 assert.doesNotMatch(markup,/Warnings unknown|Content warnings unknown|Price unknown|Release \?|>Unknown<|feature unknown|>—</);
}
const unratedWarning=load({...payload,rows:[fixtureRow(101,'Warning fixture','',false,'','','','unknown').map((v,i)=>fields[i]==='content_warnings'?'Violence and alcohol':v)]});
const warningGame=unratedWarning.data[0];
assert.match(unratedWarning.card(warningGame),/Violence/);
assert.doesNotMatch(unratedWarning.card(warningGame),/>Unknown<|Warnings unknown/);
assert.match(unratedWarning.card(warningGame),/store-external/);
assert.match(unratedWarning.card(warningGame),/Store unknown/);
assert.ok(warningGame.warnings.includes('Alcohol / tobacco'));
assert.ok(!warningGame.warnings.includes('Drugs'));
const specific=load({...payload,rows:[fixtureRow(102,'Specific warning fixture','',false,'','','','unknown').map((v,i)=>fields[i]==='content_warnings'?'Violence Blood Gore|Fear|Online Gameplay|In-Game Purchases (Includes Random Items)|General Mature Content|Strong Language|Drugs':v)]});
const sg=specific.data[0];
for(const label of ['Violence','Blood / gore','Fear / horror','Online interaction','In-game purchases','Randomized purchases','Mature content','Language','Drugs'])assert.ok(sg.warnings.includes(label),label);
for(const mode of ['table','dense']){specific.state.mode=mode;const marks=specific.tableWarnings(sg);assert.match(marks,/>V<\/button>/);assert.match(marks,/>BG<\/button>/);assert.match(marks,/>H<\/button>/);assert.doesNotMatch(marks,/more-pill/);}
assert.match(specific.cardWarnings(sg,16),/Randomized purchases/);
const css=fs.readFileSync(path.join(__dirname,'../src-py/html-template/viewer.css'),'utf8');
const colored=specific.cardWarnings(sg,16);
assert.equal(specific.warningOrder.length,specific.warningRules.length);
assert.equal(new Set(specific.warningOrder).size,specific.warningRules.length);
assert.deepEqual([...new Set(Object.values(specific.warningImportance))].sort((a,b)=>a-b),Array.from({length:31},(_,i)=>i).filter(i=>![9,19,27].includes(i)));
assert.equal(specific.warningImportance.Photosensitivity,30);
assert.equal(specific.warningImportance['Sexual violence / assault'],29);
assert.equal(specific.warningImportance.Language,1);
assert.equal(specific.warningImportance.Discrimination,0);
for(let i=1;i<specific.warningOrder.length;i++)assert.ok(specific.warningImportance[specific.warningOrder[i-1]]>=specific.warningImportance[specific.warningOrder[i]]);
for(const [label] of specific.warningRules)assert.ok(specific.warningImportance[label]>=0&&specific.warningImportance[label]<=30,label);
const sensitive=specific.warningCategories(['In-Game Purchases, Intense Violence, mention of suicide, sexual assault, child abuse, torture, animal cruelty, flashing lights and psychological horror']);
for(const label of ['Photosensitivity','Sexual violence / assault','Child / domestic abuse','Torture','Self-harm','Animal cruelty','Extreme violence','Psychological / body horror'])assert.ok(sensitive.includes(label),label);
const negated=specific.warningCategories(['There are no depictions of sexual abuse, drug use, or self-harm in the game. It contains graphic violence and references to suicide.']);
assert.ok(!negated.includes('Sexual violence / assault'));
assert.ok(!negated.includes('Drugs'));
assert.ok(negated.includes('Self-harm'));
assert.ok(negated.includes('Extreme violence'));
assert.ok(!specific.warningCategories(['No depictions of suicide or torture.']).includes('Self-harm'));
assert.ok(!specific.warningCategories(['No depictions of suicide or torture.']).includes('Torture'));
assert.ok(specific.warningCategories(['No excessive gore, but violence is depicted. The story references suicide.']).includes('Self-harm'));
assert.ok(specific.warningCategories(['This game may contain content not appropriate for all ages: Blood, Intense Violence.']).includes('Extreme violence'));
const priorityGame={...sg,warnings:['In-game purchases','Language','Discrimination','Online interaction','Violence','Blood / gore','Extreme violence','Self-harm','Sexual violence / assault','Photosensitivity','Torture','Animal cruelty','Drugs','Nudity','Fear / horror']};
assert.deepEqual(Array.from(specific.listingWarnings(priorityGame)).slice(0,5),['Photosensitivity','Sexual violence / assault','Torture','Self-harm','Animal cruelty']);
for(const mode of ['cards','compact','table','dense']){
 specific.state.mode=mode;
 const markup=mode==='cards'||mode==='compact'?specific.card(priorityGame):specific.table([priorityGame]);
 const warnings=Array.from(markup.matchAll(/data-filter="warnings" data-value="([^"]+)"/g),m=>m[1]);
 assert.equal(warnings.length,mode==='compact'?4:mode==='cards'?9:10);
 assert.equal(warnings[0],'Photosensitivity');
 assert.doesNotMatch(markup,/⚡/u);
 assert.match(markup,/warning-medical[^>]*data-filter="warnings" data-value="Photosensitivity"[^>]*><svg class="warning-symbol"[^>]*stroke="currentColor"/);
 assert.equal(warnings[1],'Sexual violence / assault');
 assert.ok(!warnings.includes('In-game purchases'));
 assert.match(markup,/more-pill/);
}
assert.match(specific.warn(priorityGame,true),/data-value="In-game purchases"/);
assert.equal(specific.warningScore(['Violence','Violence','Blood / gore','Language']),33);
assert.equal(specific.warningScore(['Language']),1);
assert.equal(specific.warningScore([]),null);
assert.equal(specific.warningAgePoints('PEGI 18'),108);
assert.equal(specific.warningAgePoints('PEGI 12'),72);
assert.equal(specific.warningAgePoints('Required age 16+'),96);
assert.equal(specific.warningAgePoints('Unknown'),null);
assert.equal(specific.warningAgePoints('Other 18'),null);
assert.equal(specific.warningScore(['Violence','Violence','Blood / gore','Language'],'PEGI 18'),141);
assert.equal(specific.warningScore([],'PEGI 18'),108);
assert.equal(specific.warningScore(['Violence'],'Unknown'),15);
assert.equal(specific.warningScore([],'Unknown'),null);
assert.equal(specific.warningScore(['Language'],'Unknown'),1);
const sd=specific.steamDescriptors;
const decoded=Array.from(specific.warningCategories(['Steam content descriptor IDs: 1','2','5']));
assert.deepEqual(decoded,[sd[1].label,sd[2].label,sd[5].label]);
assert.deepEqual(Array.from(specific.warningCategories(['Steam content descriptor IDs: 3, 4','99'])),[sd[3].label,sd[4].label]);
assert.deepEqual(Array.from(specific.warningCategories(['Steam content descriptor IDs: 99'])),[]);
assert.deepEqual(Array.from(specific.warningCategories(['1','2'])),[]);
assert.equal(specific.warningScore(decoded),38);
assert.equal(specific.warningScore([sd[1].label,sd[3].label,sd[4].label]),28);
assert.equal(specific.warningScore([sd[2].label,'Violence']),20);
assert.equal(specific.warningScore([sd[2].label,'Violence','Blood / gore']),32);
assert.equal(specific.warningScore([sd[1].label,'Nudity','Sexual content']),34);
assert.equal(specific.warningScore([sd[5].label,'Mature content']),6);
assert.equal(specific.warningScore([sd[2].label,'Self-harm'],'PEGI 18'),151);
assert.equal(new Set(Object.values(sd).map(d=>specific.warningSymbol(d.label))).size,5);
for(const label of specific.warningOrder){
 const level=specific.warningImportance[label];
 const cls=specific.warningClass(label);
 assert.match(cls,new RegExp('warning-level-'+level+'$'));
 const strength=Math.floor(level/3)*.1+level%3*.01;
 assert.ok(css.includes('.pill.warning-level-'+level+'{--warning-strength:'+strength.toFixed(2)+'}'));
}
assert.match(css,/--warning-bg:hsl\(var\(--warning-hue\),calc\(12% \+ var\(--warning-chroma\) \* var\(--warning-strength\)\),calc\(7% \+ 25% \* var\(--warning-strength\)\)\)/);
assert.equal(specific.warningClass('Violence'),'warning warning-violence warning-level-15');
assert.equal(specific.warningClass('Extreme violence'),'warning warning-violence warning-level-18');
assert.equal(specific.warningClass('Nudity'),'warning warning-intimate warning-level-13');
assert.equal(specific.warningClass('Sexual violence / assault'),'warning warning-intimate warning-level-29');
for(const descriptor of Object.values(sd)){
 assert.ok(css.includes('.pill.warning-'+descriptor.tone+'{--warning-hue:'));
 assert.match(specific.warningClass(descriptor.label),/warning-steam-/);
}
assert.match(source,/warningOrder\.map\(label=>'<span class="pill '\+warningClass\(label\)/);
// Active filter chips must reuse the exact listing palette, not a second taxonomy.
for(const label of specific.warningOrder){
 const markup=specific.activeFilterChip('warnings',label);
 assert.ok(markup.includes('class="pill '+specific.warningClass(label)+' active-filter-chip"'),label);
 assert.match(markup,/aria-label="Remove Content warnings:/);
 assert.doesNotMatch(markup,/aria-pressed=/);
}
assert.match(specific.activeFilterChip('age','PEGI 18'),/class="pill age-rating warning-level-27 active-filter-chip"/);
assert.match(specific.activeFilterChip('genres','Action'),/class="pill genre active-filter-chip"/);
assert.match(specific.activeFilterChip('controller','full'),/class="feature yes active-filter-chip"/);
assert.match(specific.activeFilterChip('availability','Offer available'),/class="pill availability-yes active-filter-chip"/);
assert.match(specific.activeStoreChip('steam'),/store-steam active-filter-chip/);
assert.match(css,/\.pill\[aria-pressed=true\],\.pill\[aria-pressed=true\]:hover\{\s*filter:brightness\(1\.8\) saturate\(1\.45\);\s*border-color:#fafafa;/);
const toneGame={...sg,warnings:['Violence','Extreme violence','Sexual violence / assault','Nudity',sd[2].label]};
for(const mode of ['cards','compact','table','dense']){
 specific.state.mode=mode;
 const markup=mode==='cards'||mode==='compact'?specific.card(toneGame):specific.table([toneGame]);
 assert.match(markup,/warning-violence warning-level-18/);
 assert.match(markup,/warning-violence warning-level-15/);
 assert.match(markup,/warning-intimate warning-level-29/);
 assert.match(markup,/warning-steam-violent warning-level-20/);
}
assert.match(specific.warn(toneGame,true),/warning-intimate warning-level-13/);
const descriptorGame={...sg,warnings:Object.values(sd).map(d=>d.label),warningText:['Steam content descriptor IDs: 1','2','3','4','5']};
for(const mode of ['cards','compact','table','dense']){
 specific.state.mode=mode;
 const markup=mode==='cards'||mode==='compact'?specific.card(descriptorGame):specific.table([descriptorGame]);
 assert.match(markup,/warning-steam-adult/);
 assert.match(markup,/warning-steam-violent/);
 assert.match(markup,/class="warning-symbol"/);
 assert.equal((markup.match(/class="warning-symbol"/g)||[]).length,mode==='compact'?4:5);
}
const descriptorDetails=specific.warn({...descriptorGame,warningText:['Original & <warning>','Steam content descriptor IDs: 1','2','3','4','5','Another note']},true);
assert.match(descriptorDetails,/Original &amp; &lt;warning&gt;/);
assert.match(descriptorDetails,/Another note/);
assert.match(descriptorDetails,/Steam: General mature content/);
assert.doesNotMatch(descriptorDetails,/Steam content descriptor IDs:|class="detail-warning">\d+<\/p>/);
const unknownDescriptorDetails=specific.warn({...descriptorGame,warnings:[],warningText:['Steam content descriptor IDs: 99','100']},true);
assert.match(unknownDescriptorDetails,/Content warnings unknown/);
assert.doesNotMatch(unknownDescriptorDetails,/Steam content descriptor IDs:|class="detail-warning">\d+<\/p>/);

const aged=load({...payload,rows:[
 fixtureRow(301,'Younger many warnings','',true,'https://store.steampowered.com/app/301/','','','unknown').map((v,i)=>fields[i]==='content_warnings'?'Extreme violence|Blood|Drugs|Nudity':fields[i]==='age_rating'?'PEGI 12':v),
 fixtureRow(302,'Older fewer warnings','',true,'https://store.steampowered.com/app/302/','','','unknown').map((v,i)=>fields[i]==='content_warnings'?'Violence|Blood':fields[i]==='age_rating'?'PEGI 18':v),
 fixtureRow(303,'Age only','',true,'https://store.steampowered.com/app/303/','','','unknown').map((v,i)=>fields[i]==='age_rating'?'PEGI 16':v),
 fixtureRow(304,'Unknown both','',true,'https://store.steampowered.com/app/304/','','','unknown')
]},{sort:'warningScore'});
assert.equal(aged.state.dir,-1);
assert.deepEqual(Array.from(aged.filtered(),g=>g.id),[301,302,303,304]);
assert.equal(aged.data.find(g=>g.id===302).warningScore,140);
assert.equal(aged.warningScoreDetail(aged.data.find(g=>g.id===302)),'140 (warnings: 32; age: 108)');
assert.equal(aged.warningScoreDetail(aged.data.find(g=>g.id===303)),'96 (warnings: unknown; age: 96)');
aged.state.dir=1;
assert.deepEqual(Array.from(aged.filtered(),g=>g.id),[303,302,301,304]);
assert.match(template,/<option value="warningScore">Warning score<\/option>/);
const warningRow=(id,title,group,steam,url,warnings,genre='Action')=>fixtureRow(id,title,group,steam,url,'',genre,'unknown').map((v,i)=>fields[i]==='content_warnings'?warnings:v);
const w=load({...payload,rows:[
 warningRow(201,'Both','both',true,'https://store.steampowered.com/app/201/','Violence|Blood|Drugs'),
 warningRow(202,'Both (Epic)','both',false,'https://store.epicgames.com/p/both','Violence|Blood'),
 warningRow(203,'Violence only','',true,'https://store.steampowered.com/app/203/','Violence'),
 warningRow(204,'Blood only','',false,'https://store.epicgames.com/p/blood','Blood'),
 warningRow(205,'Split','split',true,'https://store.steampowered.com/app/205/','Violence'),
 warningRow(206,'Split (Epic)','split',false,'https://store.epicgames.com/p/split','Blood'),
 warningRow(207,'No metadata','',true,'https://store.steampowered.com/app/207/',''),
 warningRow(208,'Language only','',true,'https://store.steampowered.com/app/208/','Strong language'),
 warningRow(209,'Second both','',true,'https://store.steampowered.com/app/209/','Violence|Blood','RPG')
]},{sort:'warningScore'});
assert.equal(w.state.dir,-1);
const wid=()=>Array.from(w.filtered(),g=>g.id);
assert.equal(wid()[0],201);
assert.equal(wid().at(-1),207);
assert.equal(w.data.find(g=>g.id===201).warningScore,43);
assert.equal(w.data.find(g=>g.id===208).warningScore,1);
w.state.dir=1;
assert.equal(wid()[0],208);assert.equal(wid().at(-1),207);
w.state.dir=-1;
w.state.filters.warnings=new Set(['Violence']);
assert.equal(w.computeFacetCounts(w.data,['warnings']).warnings.get('Blood / gore'),2);
w.state.filters.warnings.add('Blood / gore');
assert.deepEqual(wid(),[201,209]); // Cannot combine warnings across storefront entries
assert.equal(w.computeFacetCounts(w.data,['warnings']).warnings.get('Drugs'),1);
assert.equal(w.storeCounts().get('steam'),2);
assert.equal(w.storeCounts().get('epic'),1);
w.state.filters.genres=new Set(['RPG']);
assert.deepEqual(wid(),[209]);
const wc=w.computeFacetCounts(w.data,['warnings','genres']);
assert.equal(wc.genres.get('Action'),1);
assert.equal(wc.warnings.get('Drugs'),undefined);
w.state.filters.genres.add('Action');
assert.deepEqual(wid(),[201,209]);
assert.match(source,/warningSymbol\(label\)\+' · '\+esc\(label\)/);
assert.doesNotMatch(source,/⚡/u);
specific.state.mode='table';
const purchaseGame={...sg,warnings:['In-game purchases','Randomized purchases','Gambling','Drugs']};
const purchaseMarks=specific.tableWarnings(purchaseGame);
const capGame={...sg,controller:'full',single:true,multi:true,coop:true,pvp:false,local:true,online:true,split:true,age:'PEGI 13'};
assert.equal((specific.flags(capGame,false,true).match(/class="feature /g)||[]).length,5);
assert.equal((specific.flags(capGame).match(/class="feature /g)||[]).length,8);
assert.equal((specific.flags(capGame,true).match(/class="feature /g)||[]).length,8);
for(const mode of ['table','dense']){
 specific.state.mode=mode;
 const markup=specific.table([capGame]);
 assert.equal((markup.match(/class="feature /g)||[]).length,5);
 assert.match(markup,/data-value="PEGI 13"[^>]*>13<\/button>/);
 const marks=specific.tableWarnings(sg);
 assert.equal((marks.match(/data-filter="warnings"/g)||[]).length,specific.listingWarnings(sg).length);
}
assert.match(specific.tableAge({...capGame,age:'Required age 18+'}),/data-value="Required age 18\+"[^>]*>18<\/button>/);
assert.equal(specific.tableAge({...capGame,age:'Unknown'}),'');
specific.state.mode='cards';
assert.match(specific.card(capGame),/>PEGI 13<\/button>/);
assert.equal((specific.card(capGame).match(/class="feature /g)||[]).length,8);
specific.state.mode='compact';
const compactFixture={...capGame,year:2025,rating:91,availability:'Offer available',warnings:['Violence',sd[2].label]};
const compactCard=specific.card(compactFixture);
assert.doesNotMatch(compactCard,/class="feature |class="features"|class="meta"|class="card-status"|class="rating"|2025|91\/100|availability-icon/);
specific.state.mode='cards';
const fullCard=specific.card(compactFixture);
assert.match(fullCard,/>2025<\/span>/);
assert.match(fullCard,/>91\/100<\/span>/);
assert.match(fullCard,/availability-icon/);
specific.state.mode='compact';
assert.match(compactCard,/data-value="Violence"[^>]*>V<\/button>/);
assert.match(compactCard,/warning-steam-violent[^>]*><svg class="warning-symbol"/);
assert.match(specific.cardWarnings({...capGame,warnings:['Violence']},4),/>Violence<\/button>/);
specific.state.mode='table';
assert.match(purchaseMarks,/data-value="In-game purchases"[^>]*><svg class="warning-symbol warning-money"[^>]*viewBox="0 0 24 24"/);
assert.match(purchaseMarks,/data-value="Randomized purchases"[^>]*><svg class="warning-symbol warning-money warning-money-random"[^>]*viewBox="0 0 32 24"/);
for(const mode of ['cards','compact','table','dense']){
 specific.state.mode=mode;
 const markup=mode==='cards'||mode==='compact'?specific.card(purchaseGame):specific.table([purchaseGame]);
 assert.match(markup,/data-value="In-game purchases"[^>]*><svg class="warning-symbol warning-money"/);
 assert.match(markup,/data-value="Randomized purchases"[^>]*><svg class="warning-symbol warning-money warning-money-random"/);
}
assert.match(specific.warn(purchaseGame,true),/>In-game purchases<\/button>/);
assert.match(specific.warn(purchaseGame,true),/>Randomized purchases<\/button>/);
assert.match(purchaseMarks,/warning-commerce[^>]*>G<\/button>/);
assert.match(purchaseMarks,/warning-substance[^>]*>D<\/button>/);
assert.match(css,/\.pill\.warning-commerce\{--warning-hue:40;--warning-chroma:71%\}/);
assert.match(css,/\.pill\.warning-substance\{--warning-hue:82;--warning-chroma:42%\}/);
for(const tone of ['violence','blood','fear','commerce','neutral','social','substance'])assert.match(colored,new RegExp('warning-'+tone+'\\b'));
for(const mode of ['table','dense']){specific.state.mode=mode;const marks=specific.tableWarnings(sg);assert.match(marks,/warning-violence/);assert.match(marks,/warning-blood/);assert.match(marks,/warning-fear/);}

assert.equal(unratedWarning.storeCounts().get('other'),1);
assert.match(unratedWarning.storeFilterMarkup(),/Other \/ Unknown/);
const ids=()=>Array.from(v.filtered(),g=>g.id);
assert.deepEqual(ids(),[1,5,4]); // highest group ID (9), representative Steam (1)
const g=v.filtered()[0],icons=v.groupStoreLinks(g);
assert.match(icons,/store-steam/);assert.match(icons,/store-epic/);assert.match(icons,/store-xbox/);
assert.match(icons,/<button[^>]+store-xbox[^>]+data-game="9"/);
assert.equal((icons.match(/class="external store-link/g)||[]).length,3);
assert.match(v.displayPrice(g),/Steam/);
assert.match(v.displayPrice(g,true),/class="compact-offer-price"[^>]+aria-label="Price and offer metadata for Steam only"/);
assert.match(v.displayPrice(g,true),/<small class="offer-source"[^>]*>Steam<\/small>/);
assert.doesNotMatch(v.displayPrice(g),/compact-offer-price/);
const compactPrice=v.displayPrice(g,false,true);
assert.match(compactPrice,/class="price-row"[^>]+aria-label="Price and offer metadata for Steam only"/);
assert.doesNotMatch(compactPrice,/<small|class="offer-source"|>Steam</);
assert.match(compactPrice,/class="price-now"/);
v.state.mode='compact';
assert.doesNotMatch(v.card(g),/class="offer-source"/);
assert.match(v.card(g),/store-steam/);
v.state.mode='cards';
const richerCard=v.card({...g,genres:['Action','Adventure','Action'],steamGenres:['action','RPG','Strategy','Simulation','Puzzle'],tags:['ACTION','Open World','open world','Singleplayer','Story Rich','Atmospheric','Survival','Exploration']});
assert.match(richerCard,/<div class="card-cover"><button class="cover"[^]*?<\/button><div class="card-store-overlay"><span class="store-links"/);
assert.doesNotMatch(richerCard,/class="offer-source"/);
assert.match(richerCard,/aria-label="Price and offer metadata for Steam only"/);
const richerGenres=richerCard.match(/<div class="pills card-genres regular-metadata-row"[^>]*>(.*?)<\/div>/)[1];
const richerTags=richerCard.match(/<div class="pills card-tags regular-metadata-row"[^>]*>(.*?)<\/div>/)[1];
assert.equal((richerGenres.match(/data-filter=/g)||[]).length,5);
assert.equal((richerTags.match(/data-filter=/g)||[]).length,5);
assert.equal((richerGenres.match(/data-value="Action"/g)||[]).length,1);
assert.doesNotMatch(richerTags,/data-value="ACTION"/);
assert.match(richerGenres,/>\+1<\/button>/);
assert.match(richerTags,/>\+1<\/button>/);
assert.match(css,/grid-template-rows:23px 29px 29px repeat\(3,29px\) 57px auto/);
assert.match(css,/\.grid:not\(\.compact\)\s*\{\s*grid-template-columns:repeat\(auto-fill,minmax\(min\(100%,max\(260px,calc\(\(100% - 52px\) \/ 5\)\)\),1fr\)\)/);
assert.match(css,/height:57px;line-height:19px;margin:0;-webkit-line-clamp:3/);
assert.match(css,/@media\(max-width:520px\)\s*\{\s*\.grid:not\(\.compact\)\{grid-template-columns:1fr\}/);
v.state.mode='compact';
const alignedCard=v.card({...g,genres:['Action','Adventure','Action'],steamGenres:['action','RPG'],tags:['ACTION','Open World','open world','Singleplayer','Story Rich']});
assert.match(alignedCard,/<div class="card-cover"><button class="cover"[^]*?<\/button><div class="card-store-overlay"><span class="store-links"/);
assert.match(alignedCard,/<div class="heading"><button class="name"[^]*?<\/button><\/div><div class="compact-price-slot"/);
const genresRow=alignedCard.match(/<div class="pills card-genres compact-metadata-row"[^>]*>(.*?)<\/div>/)[1];
const tagsRow=alignedCard.match(/<div class="pills card-tags compact-metadata-row"[^>]*>(.*?)<\/div>/)[1];
assert.equal((genresRow.match(/data-value="Action"/g)||[]).length,1);
assert.doesNotMatch(tagsRow,/data-value="ACTION"/);
assert.equal((tagsRow.match(/data-value="Open World"/g)||[]).length,1);
assert.match(genresRow,/>\+1<\/button>/);
assert.match(tagsRow,/>\+1<\/button>/);
const emptyRows=v.card({...g,genres:[],steamGenres:[],tags:[],warnings:[]});
for(const label of ['Genres','Tags','Content warnings'])assert.ok(emptyRows.includes('aria-label="'+label+'"></div>'));
assert.match(css,/grid-template-rows:20px 25px repeat\(3,25px\)/);

assert.match(css,/\.tablebox\.dense \.table-game-info\{[^}]*flex-direction:row/);
assert.match(css,/\.tablebox \.col-stores\{width:70px\}/);
assert.match(css,/\.tablebox \.col-stores \.store-links\{width:64px;max-width:100%\}/);
assert.match(css,/\.tablebox \.col-capabilities\{width:150px\}/);
assert.match(css,/\.tablebox\.dense \.col-capabilities\{width:140px\}/);
assert.match(css,/\.feature\[aria-pressed=true\],\.feature\[aria-pressed=true\]:hover\{\s*filter:brightness\(1\.8\) saturate\(1\.45\);\s*border-color:#fafafa;/);
assert.doesNotMatch(css,/\.feature\[aria-pressed=true\]\{outline:1px solid var\(--cyan\)/);
assert.doesNotMatch(css,/\.tablebox \.col-stores\{width:\d+%/);
assert.match(css,/\.pill\.warning-intimate\{--warning-hue:274;--warning-chroma:78%\}/);
assert.match(css,/\.pill\.warning-violence\{--warning-hue:352;--warning-chroma:66%\}/);
assert.match(css,/\.pill\.warning-social\{--warning-hue:205;--warning-chroma:42%\}/);
assert.match(css,/\.tablebox \.col-stores \.store-links\{[^}]*flex-wrap:nowrap/);
assert.match(css,/\.tablebox\.dense \.compact-offer-price\{[^}]*flex-wrap:nowrap/);
assert.match(css,/\.tablebox\.dense \.compact-offer-price \.offer-source\{[^}]*white-space:nowrap/);
assert.match(v.relatedEntries(g),/Xbox/);assert.match(v.relatedEntries(g),/Epic/);
for(const mode of ['cards','compact','table','dense']){
 v.state.mode=mode;
 const markup=mode==='cards'||mode==='compact'?v.filtered().map(v.card).join(''):v.table(v.filtered());
 assert.equal((markup.match(mode==='cards'||mode==='compact'?/<article class="game">/g:/<tbody>|<tr>/g)||[]).length,mode==='cards'||mode==='compact'?3:5);
 assert.equal((markup.match(/class="store-links"/g)||[]).length,3);
 assert.match(markup,/store-xbox/);
 if(mode==='table'||mode==='dense'){
  assert.match(markup,/<th class="col-price"[^>]*>.*?<\/th><th class="col-stores" scope="col">Stores<\/th><th class="col-year"/);
  assert.match(markup,/<\/td><td class="col-stores"><span class="store-links"/);
  assert.doesNotMatch(markup,/<div class="table-game-info">[^<]*<button[^>]*>[^<]*<\/button><span class="store-links"/);
 }else assert.doesNotMatch(markup,/class="col-stores"/);
 if(mode==='dense')assert.match(markup,/<td class="col-price"><div class="compact-offer-price"/);
 else assert.doesNotMatch(markup,/class="compact-offer-price"/);
}
let counts=v.computeFacetCounts(v.data,['genres']);
assert.equal(counts.genres.get('Action'),2); // duplicate storefront counts once
assert.equal(counts.genres.get('RPG'),2);
v.state.query='example 2';assert.deepEqual(ids(),[1,4]);
assert.equal(v.storeCounts().get('steam'),1);
assert.equal(v.storeCounts().get('epic'),2);
assert.equal(v.storeCounts().get('xbox'),1);
assert.match(v.storeFilterMarkup(),/data-store-choice="xbox"/);
v.setStoreSelected('steam',true);assert.deepEqual(ids(),[1]);assert.match(v.groupStoreLinks(v.filtered()[0]),/store-epic/);
v.setStoreSelected('epic',true);assert.deepEqual(ids(),[1,4]); // OR, same game once
v.setStoreSelected('steam',false);assert.deepEqual(ids(),[8,4]);
v.setStoreSelected('epic',false);v.setStoreSelected('xbox',true);assert.deepEqual(ids(),[9]); // no URL
v.state.ranges.price={min:null,max:5};assert.deepEqual(ids(),[]); // Xbox cannot inherit Epic price
v.state.stores.clear();v.state.ranges.price={min:null,max:5};assert.deepEqual(ids(),[8]);assert.match(v.displayPrice(v.filtered()[0]),/Epic/);
v.state.filters.controller=new Set(['full']);assert.deepEqual(ids(),[]); // don't combine different store offers
v.state.filters={};v.state.ranges={};v.state.query='';v.state.sort='price';v.state.dir=1;
assert.deepEqual(ids(),[5,1,4]); // representative offer price, unknown last
// v3: shared metadata is independent of the selected storefront; explicit
// false/zero and original offer values must not be overwritten.
const sharedFields=["short_description","long_description","cover_image","developer","publisher","steam_genres","steam_tags","content_warnings","metacritic_score","recommendations_count","release_date","content_type","dlc_count","coming_soon","steam_categories","age_rating","controller_support","single_player","multiplayer","coop","pvp","local_multiplayer","online_multiplayer","split_screen"];
const steamValues={cover_image:'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/10/abcdef/header_alt_assets_25.jpg?t=123',content_type:'game',release_date:'August 2016',dlc_count:'0',coming_soon:'false',steam_categories:'Single-player|Online Co-op',age_rating:'PEGI 12',controller_support:'full',single_player:'true',multiplayer:'true',coop:'true',pvp:'true',local_multiplayer:'false',online_multiplayer:'true',split_screen:'false',availability:'true'};
const steamRow=payload.rows[0].map((x,i)=>steamValues[fields[i]]??x);
const xboxRow=payload.rows[2].map((x,i)=>fields[i]==='single_player'?'false':fields[i]==='availability'?'unknown_not_steam':x);
const grouped=load({version:3,preview:false,fields,entries:[steamRow,xboxRow],shared_fields:sharedFields,games:[[[0,1],0,sharedFields.map(k=>Object.hasOwn(steamValues,k)?0:-1)]]});
grouped.setStoreSelected('xbox',true);
assert.deepEqual(Array.from(grouped.filtered(),g=>g.id),[9]);
const xbox=grouped.filtered()[0];
assert.equal(xbox.year,'2016');
assert.equal(xbox.dlc,0);
assert.equal(xbox.type,'game');
assert.equal(xbox.soon,false);
assert.equal(xbox.controller,'full');
assert.equal(xbox.single,false);
assert.equal(xbox.multi,true);
assert.equal(xbox.coop,true);
assert.equal(xbox.pvp,true);
assert.equal(xbox.local,false);
assert.equal(xbox.online,true);
assert.equal(xbox.split,false);
assert.equal(xbox.age,'PEGI 12');
assert.deepEqual(Array.from(xbox.categories),['Single-player','Online Co-op']);
assert.equal(xbox.price,null);
assert.equal(xbox.raw.currency,'');
assert.equal(xbox.availability,'unknown_not_steam');
assert.equal(xbox.free,null);
assert.equal(xbox.raw.cover_image,'');
const detail=grouped.detailMarkup(xbox);
assert.match(detail,/header_alt_assets_25\.jpg/);
assert.match(detail,/August 2016/);
assert.match(detail,/Online Co-op/);
assert.match(detail,/Price unavailable/);
assert.match(detail,/Shared Steam metadata:/);
for(const mode of ['cards','compact','table','dense']){
 grouped.state.mode=mode;
 const markup=mode==='cards'||mode==='compact'?grouped.card(xbox):grouped.table([xbox]);
 assert.doesNotMatch(markup,/€9\.99/);
 if(mode==='cards'||mode==='compact')assert.match(markup,/header_alt_assets_25\.jpg/);
}
grouped.state.filters.controller=new Set(['full']);
assert.deepEqual(Array.from(grouped.filtered(),g=>g.id),[9]);
grouped.state.ranges.price={min:null,max:10};
assert.equal(grouped.filtered().length,0);
grouped.state.ranges={};grouped.state.filters={};
grouped.setStoreSelected('steam',true);
assert.deepEqual(Array.from(grouped.filtered(),g=>g.id),[1]);
assert.equal(grouped.filtered()[0].price,9.99);

if(process.argv[2]){
 const full=load(JSON.parse(fs.readFileSync(process.argv[2],'utf8')));
 const expected=new Set(full.data.map(full.gameKey)).size;
 const results=full.filtered();
 assert.equal(results.length,expected);
 assert.equal(new Set(results.map(full.gameKey)).size,expected);
 assert.equal(full.collapseGames(full.data.filter(g=>g.raw.steam_member)).length,(()=>{full.setStoreSelected('steam',true);return full.filtered().length;})());
 full.state.stores.clear();
 const counts=full.storeCounts();
 for(const [key,count] of counts){full.state.stores.clear();full.setStoreSelected(key,true);assert.equal(full.filtered().length,count);}
 full.state.stores.clear();
 console.log('Real catalogue: '+full.data.length+' entries, '+expected+' unique games; Steam subset and storefront counts verified. '+JSON.stringify(Object.fromEntries(counts)));
}
console.log('Grouped viewer regression checks passed.');

const pilotRows=payload.rows.map(row=>[...row]);
pilotRows[0][fields.indexOf('content_warnings')]='Violence';
pilotRows[0][fields.indexOf('age_rating')]='PEGI 12';
pilotRows[0][fields.indexOf('short_description')]='Preserved Steam description';
const pilotSources=sharedFields.map(k=>['short_description','content_warnings','age_rating'].includes(k)?0:-1);
const pilot=load({version:3,fields,entries:pilotRows,shared_fields:sharedFields,
 games:[[[0,1,2],0,pilotSources],[[3],3,[]],[[4],4,[]]],preview:true,xbox_metadata:{
 '9':{fields:{warnings:['Violence','Extreme violence','Gambling'],age_rating:'PEGI 18',
  short_description:'Suppressed Xbox description',long_description:'Searchable Xbox story',
  developer:'Xbox studio',publisher:'Xbox publisher',genres:['Racing']}}
}});
const pilotXbox=pilot.data.find(g=>g.id===9);
assert.equal(pilotXbox.age,'PEGI 12');
assert.equal(pilotXbox.warningScore,pilot.warningImportance['Extreme violence']+pilot.warningImportance.Gambling+72);
assert.match(pilot.warningScoreDetail(pilotXbox),/Before pilot:/);
const pilotSearch=pilotXbox.search.join(' ');
for(const text of ['preserved steam description','searchable xbox story','xbox studio','xbox publisher','racing'])
 assert.ok(pilotSearch.includes(text),text);
assert.ok(!pilotSearch.includes('suppressed xbox description'));
assert.ok(!pilot.data.find(g=>g.id===8).search.join(' ').includes('searchable xbox story'));
const pilotSteam=pilot.data.find(g=>g.id===1);
assert.equal(pilotSteam.warningScore,pilotXbox.warningScore);
assert.equal(pilot.data.find(g=>g.id===8).warnings.includes('Gambling'),false);

for(const steamAge of ['', 'PEGI 18']){
 const rows=pilotRows.map(row=>[...row]);
 rows[0][fields.indexOf('age_rating')]=steamAge;
 const combined=load({version:3,fields,entries:rows,shared_fields:sharedFields,
  games:[[[0,1,2],0,pilotSources],[[3],3,[]],[[4],4,[]]],preview:true,xbox_metadata:{
   '9':{fields:{warnings:['Violence','Gambling'],age_rating:'PEGI 18'}}
 }});
 const expected=108+combined.warningImportance.Violence+combined.warningImportance.Gambling;
 for(const id of [1,9]){
  const game=combined.data.find(g=>g.id===id);
  assert.equal(game.age,'PEGI 18');
  assert.equal(game.warningScore,expected);
 }
 assert.equal(combined.data.find(g=>g.id===4).warningScore,null);
}

const reorderedGenres=load({ ...payload, rows:[
 fixtureRow(71,'Example (Steam)','same',true,'https://store.steampowered.com/app/10/','9.99','Role-Playing|Action','full'),
 fixtureRow(72,'Example (Xbox)','same',false,'','4.99','Action|Role-Playing','unknown')
]});
const genrePair=[...reorderedGenres.data];
assert.deepEqual(Array.from(genrePair[0].genres),['Role-Playing','Action']);
assert.deepEqual(Array.from(genrePair[1].genres),['Action','Role-Playing']);
const displayedGenres=markup=>[...markup.matchAll(/data-filter="genres" data-value="([^"]+)"/g)].map(m=>m[1]);
for(const [i,mode] of ['cards','compact','table','dense'].entries()){
 reorderedGenres.state.mode=mode;
 const render=g=>i<2?reorderedGenres.card(g):reorderedGenres.table([g],i===3);
 for(const g of genrePair)assert.deepEqual(displayedGenres(render(g)),i<2?['Action','Role-Playing']:['Action']);
}
for(const g of genrePair)assert.deepEqual(displayedGenres(reorderedGenres.detailMarkup(g)),['Action','Role-Playing']);
