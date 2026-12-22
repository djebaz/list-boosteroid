
'use strict';
const $=id=>document.getElementById(id);
function decodeCatalogue(payload){
  const rows=payload.version===3?payload.entries:payload.rows;
  if(![2,3].includes(payload.version)||!Array.isArray(payload.fields)||!Array.isArray(rows))throw Error('Unsupported catalogue format');
  if(new Set(payload.fields).size!==payload.fields.length)throw Error('Duplicate catalogue fields');
  return rows.map(row=>{
    if(!Array.isArray(row)||row.length!==payload.fields.length)throw Error('Invalid catalogue row');
    return Object.fromEntries(payload.fields.map((field,i)=>[field,row[i]]));
  });
}
const payload=JSON.parse($('catalogue-data').textContent);
const xboxMetadata=payload.xbox_metadata??null;
function xboxFields(i){
 const id=raw[i].boosteroid_id;
 return xboxMetadata&&Object.hasOwn(xboxMetadata,id)?xboxMetadata[id].fields:null;
}
const steamHistoryNode=$('steam-price-history');
const steamPriceHistory=steamHistoryNode?.textContent?JSON.parse(steamHistoryNode.textContent):{};
if(steamHistoryNode)steamHistoryNode.textContent='';
const xboxHistoryNode=$('xbox-price-history');
const xboxPriceHistory=xboxHistoryNode?.textContent?JSON.parse(xboxHistoryNode.textContent):{};
if(xboxHistoryNode)xboxHistoryNode.textContent='';
const priceDay=timestamp=>Math.floor(timestamp/86400)*86400;
function cataloguePriceDays(histories){
 const days=new Set();
 for(const points of histories)if(Array.isArray(points))for(const point of points)days.add(priceDay(point[0]));
 return [...days].sort((a,b)=>a-b);
}
const steamDays=cataloguePriceDays(Object.values(steamPriceHistory));
const xboxDays=cataloguePriceDays(Object.values(xboxPriceHistory).map(entry=>entry?.history));
const allPriceDays=[...new Set([...steamDays,...xboxDays])].sort((a,b)=>a-b);
function xboxRecordForEntry(row){
 const entry=Object.hasOwn(xboxPriceHistory,row.boosteroid_id)?xboxPriceHistory[row.boosteroid_id]:null;
 if(!entry||!Array.isArray(entry.history)||['beta','demo','playtest','dlc','addon','add-on'].includes(row.content_type))return null;
 return entry;
}
function recoveredSteam(row){
 const appid=payload.recovered_steam?.[row.boosteroid_id];
 return row.steam_member&&typeof appid==='string'&&/^[1-9][0-9]*$/.test(appid)?appid:'';
}
function historyForEntry(row){
 const appid=row.steam_member&&!['beta','demo','playtest'].includes(row.content_type)&&(row.store_url.match(/^https:\/\/store\.steampowered\.com\/app\/([1-9][0-9]*)\/?$/)?.[1]||recoveredSteam(row));
 return appid?steamPriceHistory[appid]:null;
}
function recentPriceUpdate(row){
 const points=historyForEntry(row);
 return points?.length>1?points[points.length-1][0]:null;
}
const isPreview=payload.preview===true,raw=decodeCatalogue(payload);
$('catalogue-data').textContent=''; // Release the serialized DOM text after decoding.
payload.rows=null;payload.entries=null;
// Legacy v2 snapshots have no relationships; build them once, never during filtering.
function legacyGames(rows){
 const groups=new Map();
 rows.forEach((r,i)=>{
  const key=r.game_group_id?'group:'+r.game_group_id:'entry:'+r.boosteroid_id;
  if(!groups.has(key))groups.set(key,[]);
  groups.get(key).push(i);
 });
 return [...groups.values()].map(members=>{
  members.sort((i,j)=>Number(rows[j].steam_member)-Number(rows[i].steam_member)||Number(rows[j].boosteroid_id)-Number(rows[i].boosteroid_id));
  return [members,members[0],[]];
 });
}
const sharedFields=['short_description','long_description','cover_image','developer','publisher','steam_genres','steam_tags','content_warnings','metacritic_score','recommendations_count','release_date','content_type','dlc_count','coming_soon','steam_categories','age_rating','controller_support','single_player','multiplayer','coop','pvp','local_multiplayer','online_multiplayer','split_screen'];
const gameRecords=payload.version===3?payload.games:legacyGames(raw);
const sourceFields=payload.version===3?payload.shared_fields:sharedFields;
if(payload.version===3&&(!Array.isArray(gameRecords)||!Array.isArray(sourceFields)||![10,sharedFields.length].includes(sourceFields.length)||sourceFields.some((field,i)=>field!==sharedFields[i])))throw Error('Invalid game schema');
const entryGame=new Array(raw.length),metadata=raw.map(()=>Object.create(null));
const unknown=v=>['','unknown','n/a','none','-'].includes(String(v??'').trim().toLowerCase());
for(const [members,representative,sources] of gameRecords){
 if(!Array.isArray(members)||!members.length||representative!==members[0]||!Array.isArray(sources)||![0,sourceFields.length].includes(sources.length))throw Error('Invalid game record');
 for(const i of members){
  if(!Number.isInteger(i)||i<0||i>=raw.length||entryGame[i])throw Error('Invalid game member');
  entryGame[i]=members;
 }
 for(const [fieldIndex,source] of sources.entries()){
  if(source===-1)continue;
  if(!Number.isInteger(source)||!members.includes(source)||!raw[source].steam_member)throw Error('Invalid metadata source');
  const field=sourceFields[fieldIndex];
  for(const i of members)if(unknown(raw[i][field])&&!unknown(raw[source][field]))metadata[i][field]=source;
 }
}
if(raw.some((_,i)=>!entryGame[i]))throw Error('Missing game member');
const warningAgeWeight=6;
function existingValue(i,field){
 const source=metadata[i][field];
 return raw[source===undefined?i:source][field];
}
function effective(i,field){
 const current=existingValue(i,field);
 if(current&&current!=='Unknown'&&(!xboxFields(i)?.age_rating||field!=='age_rating'||warningAgePoints(current)!==null))return current;
 if(!['cover_image','short_description','long_description','developer','publisher','age_rating'].includes(field))return current;
 return xboxFields(i)?.[field]||current;
}
function effectiveGenres(i){
 const genres=split(effective(i,'steam_genres'));
 return genres.length?genres:xboxFields(i)?.genres||[];
}
// Keep the legacy calculation and consolidate overlapping new evidence only.
function mergeXboxWarningLabels(existing,incoming){
 const labels=new Set(existing),xbox=new Set(incoming);
 if(labels.has('Extreme violence')||xbox.has('Extreme violence'))xbox.delete('Violence');
 if(xbox.has('Extreme violence')&&!labels.has('Extreme violence'))labels.delete('Violence');
 return [...new Set([...labels,...xbox])];
}
function effectiveWarningLabels(i){
 return mergeXboxWarningLabels(warningData(existingValue(i,'content_warnings')).categories,xboxFields(i)?.warnings);
}
const warningCache=new Map();
function warningData(value){
 if(!warningCache.has(value)){const parts=split(value);warningCache.set(value,{parts,categories:warningCategories(parts)});}
 return warningCache.get(value);
}

const split=v=>v?v.split('|').filter(Boolean):[];
const bool=v=>v==='true'?true:v==='false'?false:null;
const num=v=>v!==''&&Number.isFinite(Number(v))?Number(v):null;
// Categories are text-derived, not official content ratings; raw warnings are retained.
// Steamworks documents these IDs for UGC; store usage is corroborated by
// cached store descriptions and community Store API analysis.
const steamDescriptors={
 1:{label:'Steam: Some nudity or sexual content',short:'SN',tone:'steam-intimate',path:'<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z"/><circle cx="12" cy="12" r="2.5"/>'},
 2:{label:'Steam: Frequent violence or gore',short:'FV',tone:'steam-violent',path:'<path d="m3 3 6 2 11 11-4 4L5 9 3 3ZM14 14l6 6M13 18l5-5M21 3l-6 2-4 4M3 21l5-5"/>'},
 3:{label:'Steam: Adult-only sexual content',short:'AO',tone:'steam-adult',path:'<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4M12 14v3"/>'},
 4:{label:'Steam: Frequent nudity or sexual content',short:'FN',tone:'steam-frequent',path:'<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z"/><path d="M12 9v6m-3-3h6"/>'},
 5:{label:'Steam: General mature content',short:'SM',tone:'steam-mature',path:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z M12 8v5m0 3h.01"/>'}
};
const steamDescriptorList=Object.values(steamDescriptors);
const steamDescriptorByLabel=new Map(steamDescriptorList.map(d=>[d.label,d]));
const warningRules=[
 ["Photosensitivity","PS",/\b(photosensitiv\w*|flashing (?:lights|images)|strobe lights?|epilep\w*)\b/i],
 ["Sexual violence / assault","SV",/\b(rape|sexual (?:assault|violence|abuse)|non.consensual sex(?:ual (?:acts|activity|contact))?)\b/i],
 ["Child / domestic abuse","AB",/\b(child abuse|domestic (?:abuse|violence)|violence against children|abuse of children)\b/i],
 ["Torture","T",/\b(torture|tortured|torturing)\b/i],
 ["Animal cruelty","AC",/\b(animal (?:abuse|cruelty)|violence against (?:children and )?animals|cruelty to animals)\b/i],
 ["Extreme violence","V!",/\b(?:(?:extreme|graphic|intense) (?:violence|combat|gore)|violent dismemberment)\b/i],
 ["Psychological / body horror","PH",/\b(?:psychological|body) horror\b/i],
 ["Violence","V",/\b(violence|violent|combat|brutal(?:ity)?|shooting|killing|killings)\b/i],
 ["Blood / gore","BG",/\b(blood(?:y)?|gore|gory|dismemberment|mutilation)\b/i],
 ["Language","L",/\b(?:(?:bad|strong|offensive|coarse|explicit|foul|mild) language|profanity|swearing|cursing)\b/i],
 ["Nudity","N",/\b(nudity|nude|naked)\b/i],
 ["Sexual content","S",/\b(sexual|sex|erotic|sexualised|sexualized)\b/i],
 ["Gambling","G",/\b(gambling|casino|betting)\b/i],
 ["In-game purchases","$",/\b(in.game purchases?|microtransactions?)\b/i],
 ["Randomized purchases","$?",/\b(loot boxes?|random(?:ized|ised)? items|random(?:ized|ised)? purchases)\b/i],
 ["Drugs","D",/\b(drugs?|narcotics|substance abuse|drug use)\b/i],
 ["Alcohol / tobacco","AT",/\b(alcohol(?:ic)?|tobacco|drinking alcohol|smoking)\b/i],
 ["Fear / horror","H",/\b(fear|horror|disturbing|frightening|scary|terror)\b/i],
 ["Discrimination","Dsc",/\b(discrimination|racism|hate speech)\b/i],
 ["Self-harm","SH",/\b(self.harm|suicide)\b/i],
 ["Mature content","M",/\b(?:general mature content|mature themes|adult themes|mature content)\b/i],
 ["Online interaction","ON",/\b(?:online gameplay|online interaction(?:s)?|users interact|user.generated content|unmoderated chat)\b/i],
 ["Other warning","!",/(?!)/],
 ...steamDescriptorList.map(d=>[d.label,d.short,/(?!)/]),
];
const warningShort=Object.fromEntries(warningRules.map(([label,short])=>[label,short]));
// Semantic hue families; intensity follows editorial display importance, not an official severity scale.
const warningTones={
 'Photosensitivity':'medical','Sexual violence / assault':'intimate','Child / domestic abuse':'violence','Torture':'blood','Animal cruelty':'violence','Extreme violence':'violence','Psychological / body horror':'fear',
 'Violence':'violence','Blood / gore':'blood','Self-harm':'blood',
 'Fear / horror':'fear','Sexual content':'intimate','Nudity':'intimate',
 'Drugs':'substance','Alcohol / tobacco':'substance',
 'Language':'social','Discrimination':'social','Mature content':'social',
 'Gambling':'commerce','In-game purchases':'commerce','Randomized purchases':'commerce',
 'Online interaction':'neutral','Other warning':'neutral',
 ...Object.fromEntries(steamDescriptorList.map(d=>[d.label,d.tone]))
};
// Display priority only, not a clinical or official age/severity classification.
const warningPriorityLevels={
 30:['Photosensitivity'],
 29:['Sexual violence / assault'],
 28:[steamDescriptors[3].label],
 26:['Torture'],
 25:['Child / domestic abuse'],
 24:[steamDescriptors[4].label],
 23:['Self-harm'],
 22:['Animal cruelty'],
 21:['Sexual content'],
 20:[steamDescriptors[2].label],
 18:['Extreme violence'],
 17:['Blood / gore'],
 16:['Psychological / body horror'],
 15:['Violence'],
 14:['Fear / horror'],
 13:['Nudity'],
 12:[steamDescriptors[1].label],
 11:['Drugs'],
 10:['Gambling'],
 8:['Randomized purchases'],
 7:['Alcohol / tobacco'],
 6:[steamDescriptors[5].label],
 5:['Mature content'],
 4:['Other warning'],
 3:['In-game purchases'],
 2:['Online interaction'],
 1:['Language'],
 0:['Discrimination']
};
const warningOrder=Array.from({length:31},(_,i)=>30-i).flatMap(level=>warningPriorityLevels[level]||[]);
const warningRank=new Map(warningOrder.map((label,i)=>[label,i]));
const warningImportance=Object.fromEntries(Object.entries(warningPriorityLevels).flatMap(([level,labels])=>labels.map(label=>[label,Number(level)])));
// Share the same semantic family and intensity across listing, detail and guide badges.
function warningClass(label){
 return 'warning warning-'+(warningTones[label]||'neutral')+' warning-level-'+(warningImportance[label]??0);
}
// Exclude clear negative descriptor lists, but keep affirmative clauses after
// punctuation or contrasts. This is intentionally a bounded text heuristic.
function affirmativeWarningText(part){
 return part.replace(/\b(?:no\s+(?:(?:explicit\s+)?(?:depictions?|references?|mentions?|scenes?|instances?|content)\s+(?:of|to)\s+)?|(?:does|do|did)\s+not\s+(?:contain|include|depict|feature|show|portray)\s+|(?:contains?|includes?|features?)\s+no\s+)(?!t appropriate\b|n[- ]human\b)[^.!?;\n]*?(?=\s+\b(?:but|however|although|yet|except|whereas)\b|[.!?;\n]|$)/gi,' ')
 .replace(/\bnon[- ]sexual\s+(?=nudity\b)/gi,'');
}
// Consume only numeric continuations of the explicitly labelled ID field.
function warningCategories(parts){
 const labels=new Set();
 let descriptorTail=false;
 for(const part of parts){
  const marker=part.trim().match(/^Steam content descriptor IDs:\s*(\d+(?:\s*[, ]\s*\d+)*)\s*$/i);
  if(marker||(descriptorTail&&/^\d+(?:\s*[, ]\s*\d+)*$/.test(part.trim()))){
   descriptorTail=true;
   for(const id of (marker?marker[1]:part).match(/\d+/g)||[]){
    if(Object.hasOwn(steamDescriptors,id))labels.add(steamDescriptors[id].label);
   }
   continue;
  }
  descriptorTail=false;
  if(/^Steam content descriptor IDs:/i.test(part.trim()))continue;
  const affirmative=affirmativeWarningText(part);
  const hits=warningRules.filter(([, ,re])=>re.test(affirmative)).map(([label])=>label);
  if(/\b(?:violence|fear|sex|nudity)\s+language\b/i.test(affirmative)||/^language$/i.test(affirmative.trim()))hits.push('Language');
  for(const label of hits)labels.add(label);
  if(!hits.length&&!/^\d+(?:\s*[, ]\s*\d+)*$/.test(part.trim()))labels.add('Other warning');
 }
 return [...labels];
}

// Use only the catalogue's approved groups and verified Microsoft overlays.
const sharedXboxWarnings=new Map();
if(xboxMetadata)for(const [members] of gameRecords){
 const steam=members.filter(i=>raw[i].steam_member);
 const xbox=members.filter(i=>!raw[i].steam_member&&(xboxFields(i)?.warnings?.length||xboxFields(i)?.age_rating));
 if(!steam.length||!xbox.length)continue;
 const participants=[...steam,...xbox];
 const existingAge=participants.map(i=>existingValue(i,'age_rating')).find(age=>warningAgePoints(age)!==null);
 const xboxAge=xbox.map(i=>xboxFields(i).age_rating).find(age=>warningAgePoints(age)!==null);
 const before=participants.flatMap(i=>warningData(existingValue(i,'content_warnings')).categories);
 const incoming=xbox.flatMap(i=>xboxFields(i).warnings??[]);
 const warnings=mergeXboxWarningLabels(before,incoming);
 const addsWarnings=warnings.some(label=>!before.includes(label));
 if(!addsWarnings&&(existingAge||!xboxAge))continue;
 for(const i of participants){
  const microsoft=[];
  if(!existingAge&&xboxAge)microsoft.push('age rating');
  if(addsWarnings)microsoft.push('warnings');
  sharedXboxWarnings.set(i,{age:existingAge||xboxAge||'Unknown',warnings,microsoft});
 }
}

const data=raw.map((r,i)=>({raw:r,index:i,metadata:metadata[i],id:Number(r.boosteroid_id),name:r.title,store:r.steam_member?'Steam':'Non-Steam',year:effective(i,'release_date').match(/\b(?:19|20)\d{2}\b/)?.[0]||'',rating:num(effective(i,'metacritic_score')),price:bool(r.is_free)===true?0:num(r.price_current),original:num(r.price_original),discount:num(r.discount_percent),recommendations:num(effective(i,'recommendations_count')),dlc:num(effective(i,'dlc_count')),type:effective(i,'content_type')||'Unknown',collection:r.boosteroid_collection||'Unknown',genres:split(r.boosteroid_genres),steamGenres:effectiveGenres(i),tags:split(effective(i,'steam_tags')),categories:split(effective(i,'steam_categories')),warningText:warningData(effective(i,'content_warnings')).parts,warnings:sharedXboxWarnings.get(i)?.warnings??effectiveWarningLabels(i),age:sharedXboxWarnings.get(i)?.age??(effective(i,'age_rating')||'Unknown'),availability:r.availability==='true'?'Offer available':r.availability||'Unknown',free:bool(r.is_free),soon:bool(effective(i,'coming_soon')),controller:effective(i,'controller_support')||'unknown',single:bool(effective(i,'single_player')),multi:bool(effective(i,'multiplayer')),coop:bool(effective(i,'coop')),pvp:bool(effective(i,'pvp')),local:bool(effective(i,'local_multiplayer')),online:bool(effective(i,'online_multiplayer')),split:bool(effective(i,'split_screen'))}));
const dataById=new Map(data.map(g=>[g.id,g]));
const games=gameRecords.map(([members,representative])=>({members:members.map(i=>data[i]),representative:data[representative]}));
for(const game of games)for(const g of game.members)g.game=game;
const gameKey=g=>g.raw.game_group_id?'group:'+g.raw.game_group_id:'entry:'+g.id;
const groupMembers=g=>g.game.members;
const siblings=g=>groupMembers(g).filter(other=>other.id!==g.id);
const value=(g,field)=>effective(g.index,field);
// Select one matching representative, preserving offer-specific constraints.
function matchingGames(predicate){
 const result=[];
 for(const game of games){
  let representative=null,newest=0;
  for(const g of game.members)if(predicate(g)){
   if(!representative)representative=g; // Python preference order (Steam, newest).
   newest=Math.max(newest,g.id);
  }
  if(representative)result.push({representative,newest});
 }
 return result;
}
// Compatibility helper for existing offline consumers; runtime filters use games.
function collapseGames(rows){const selected=new Set(rows);return matchingGames(g=>selected.has(g));}
function provenance(g,field){
 const index=g.metadata[field];
 return index===undefined?'':'Steam · shared from '+raw[index].title+' (#'+raw[index].boosteroid_id+')';
}
function sharedNote(g){
 const fields=Object.keys(g.metadata);
 const steam=fields.length?'Shared Steam metadata: '+fields.map(k=>k.replaceAll('_',' ')).join(', ')+'. Sources: '+[...new Set(fields.map(k=>provenance(g,k)))].join('; '):'';
 const xbox=xboxFields(g.index);
 const sharedXbox=xbox?Object.entries(xbox).filter(([field,v])=>{
  if(field==='genres')return g.steamGenres===v;
  if(sharedXboxWarnings.has(g.index)&&['warnings','age_rating'].includes(field))return false;
  if(field==='warnings')return v.some(label=>!warningData(existingValue(g.index,'content_warnings')).categories.includes(label));
  const original=existingValue(g.index,field);
  return (!original||original==='Unknown'||field==='age_rating'&&warningAgePoints(original)===null)&&value(g,field)===v;
 }).map(([field])=>field.replaceAll('_',' ')):[];
 sharedXbox.push(...(sharedXboxWarnings.get(g.index)?.microsoft??[]));
 return [steam,sharedXbox.length?'Microsoft Store metadata: '+sharedXbox.join(', ')+'.':''].filter(Boolean).join(' ');
}
const paths={gamepad:'<path d="M6 8h12a4 4 0 0 1 3.8 3l1 4.4a3 3 0 0 1-4.8 3l-3-2.4H9l-3 2.4a3 3 0 0 1-4.8-3l1-4.4A4 4 0 0 1 6 8Z"/><path d="M7 11v5m-2.5-2.5h5M16 12h.01M19 15h.01"/>',user:'<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',users:'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/><circle cx="9" cy="7" r="4"/>',coop:'<path d="m2 12 5-5 4 3 3-3 8 7-4 5-4-1-3 2-8-7Z"/><path d="m8 12 3 3 3-3 4 4"/>',search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',filter:'<path d="M3 5h18l-7 8v6l-4 2v-8Z"/>',cards:'<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 11h18M7 15h10M7 18h6"/>',compact:'<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/>',table:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 15h18M10 4v16"/>',dense:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 7h18M3 11h18M3 15h18M3 19h18M9 3v18M15 3v18"/>'};
Object.assign(paths,{pvp:'<path d="m3 3 15 15M21 3 6 18M3 3v5l5-5M21 3v5l-5-5M3 21l6-6m6 0 6 6"/>',local:'<path d="M3 5h18v13H3zM7 21h10M9 18v3m6-3v3"/><path d="M12 5v13"/>',online:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a16 16 0 0 1 0 18M12 3a16 16 0 0 0 0 18"/>',split:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 5v14"/>',external:'<path d="M13 5h6v6m0-6-9 9M19 13v6H5V5h6"/>',image:'<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8" cy="8" r="1.5"/><path d="m3 17 6-6 4 4 3-3 5 5"/>'});
paths.prices='<path d="M3 4v16h18M6 10l5 5 5-7 5 3"/>';
const icon=n=>`<svg viewBox="0 0 24 24" aria-hidden="true">${paths[n]||''}</svg>`;
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

// The versioned format contains escaped text and fixed style runs, never source HTML.
const descriptionFormat='@boosteroid-description-v1\n';
const descriptionStyles={
 bold:['<strong>','</strong>'],italic:['<em>','</em>'],
 'bold-italic':['<strong><em>','</em></strong>'],
 major:['<span class="description-heading description-heading-major" role="heading" aria-level="4">','</span>'],
 minor:['<span class="description-heading description-heading-minor" role="heading" aria-level="5">','</span>']
};
const decodeDescriptionText=text=>text.replace(/&(?:amp|lt|gt);/g,entity=>({'&amp;':'&','&lt;':'<','&gt;':'>'}[entity]));
function descriptionRuns(value,render=false){
 const text=String(value??'');
 if(!text.startsWith(descriptionFormat))return render?esc(text):text;
 const body=text.slice(descriptionFormat.length);
 const pattern=/<(bold|italic|bold-italic|major|minor)>([^<]*)<\/\1>/g;
 const literal=part=>render?esc(decodeDescriptionText(part)):decodeDescriptionText(part);
 let output='',offset=0;
 for(const match of body.matchAll(pattern)){
  output+=literal(body.slice(offset,match.index));
  const content=literal(match[2]);
  output+=render?descriptionStyles[match[1]][0]+content+descriptionStyles[match[1]][1]:content;
  offset=match.index+match[0].length;
 }
 return output+literal(body.slice(offset));
}
const fields={controller:['Controller support','gamepad'],single:['Single-player','user'],multi:['Multiplayer','users'],coop:['Co-op','coop'],pvp:['PvP','pvp'],local:['Local multiplayer','local'],online:['Online multiplayer','online'],split:['Split screen','split']};
const groups={type:'Content type',collection:'Collection',genres:'Boosteroid genres',steamGenres:xboxMetadata?'Genres':'Steam genres',tags:'Steam tags',age:'Age rating',warnings:'Content warnings',availability:'Offer availability',free:'Free game',soon:'Coming soon',controller:'Controller support',single:'Single-player',multi:'Multiplayer',coop:'Co-op',pvp:'PvP',local:'Local multiplayer',online:'Online multiplayer',split:'Split screen'};
// Translate acquisition codes for display without changing their filter values.
function availabilityLabel(value){
 const v=String(value??'');
 const labels={
  'Offer available':'Offer available','true':'Offer available',
  coming_soon:'Coming soon',no_offer:'No offer',delisted:'Delisted',unlisted:'Unlisted',
  check_package:'Check purchase package',requires_base:'Requires base game',
  invite_only:'Invitation only',ea_play:'EA Play subscription',
  unknown_not_steam:'Offer status unavailable (non-Steam storefront)',
  unknown_missing_appid:'Offer status unavailable (Steam App ID missing)',
  unknown_missing_json:'Offer status unavailable (Steam metadata missing)',
  unknown_api_success_false:'Offer status unavailable (Steam returned no data)',
  unknown_invalid_json:'Offer status unavailable (invalid Steam metadata)',
  unknown_appid_redirect:'Offer status unavailable (Steam App ID mismatch)',
  unknown_variant_appid:'Offer status unavailable (variant App ID mismatch)',
  unknown_playtest:'Offer status unavailable (playtest)'
 };
 return Object.hasOwn(labels,v)?labels[v]:'Offer status unavailable';
}
const stateLabel=(v,k)=>k==='availability'?availabilityLabel(v):v==='null'?'Unknown':v==='true'?(k==='free'?'Free':k==='soon'?'Coming soon':'Supported'):v==='false'?(k==='free'?'Not free':k==='soon'?'Not coming soon':'Not supported'):v==='unknown'?'Unknown':v==='full'?'Full support':v==='partial'?'Partial support':v;
const state={mode:'cards',stores:new Set(),query:'',sort:'id',dir:-1,page:1,size:4,filters:{},desktopOpen:false,ranges:{}};
const modes=[['cards','Cards','cards',50],['compact','Compact cards','compact',100],['table','Table','table',200],['dense','Compact table','dense',400],['prices','Prices','prices',50]];
const demoSizes=isPreview?{cards:4,compact:6,table:6,dense:10,prices:6}:Object.fromEntries(modes.map(([k,,,size])=>[k,size]));state.size=demoSizes[state.mode];let manualSize=false;let currentDetail=null;let lastFocus=null;
const preferenceKey='boosteroid-viewer-preferences-v1';
const rangeFields={price:['Price (EUR)',0.01],year:['Release year',1],rating:['Steam-sourced Metacritic score',1]};
const pageSizes=[4,6,10,24,48,50,100,200,400],sortKeys=['name','id','year','rating','price','priceUpdated','type','collection','recommendations','dlc','warningScore'];
function loadPreferences(){try{const p=JSON.parse(localStorage.getItem(preferenceKey)||'{}');if(modes.some(([k])=>k===p.mode))state.mode=p.mode;if(sortKeys.includes(p.sort)){state.sort=p.sort;state.dir=state.sort==='id'?-1:(p.dir===1||p.dir===-1)?p.dir:['year','rating','recommendations','dlc','warningScore','priceUpdated'].includes(state.sort)?-1:1;}if(p.manualSize===true&&pageSizes.includes(p.size)&&(isPreview||![4,6].includes(p.size))){state.size=p.size;manualSize=true;}else{state.size=demoSizes[state.mode];manualSize=false;}}catch{}}
let nextViewAnchor=null,lastViewAnchor=null;
function changeViewMode(mode,anchorId){
 if(!Object.hasOwn(demoSizes,mode)||state.mode===mode)return false;
 const items=filtered(),previousStart=(state.page-1)*state.size;
 const anchor=dataById.get(anchorId);
 const match=anchor?items.findIndex(g=>gameKey(g)===gameKey(anchor)):-1;
 const index=match<0?Math.min(previousStart,items.length-1):match;
 state.mode=mode;
 if(!manualSize)state.size=demoSizes[mode];
 state.page=Math.max(1,Math.floor(index/state.size)+1);
 nextViewAnchor=match>=0?items[index].id:null;
 return true;
}
function resultsViewportTop(){
 return Math.max(0,$('views').closest('.toolbar').getBoundingClientRect().bottom)+8;
}
function viewResult(title){return title.closest('.game,tr')||title;}
function visibleViewAnchor(){
 if(lastViewAnchor&&Math.abs(window.scrollY-lastViewAnchor.scrollY)<=2&&
    $('results').querySelector('button.name[data-game="'+lastViewAnchor.id+'"]'))return lastViewAnchor.id;
 const top=resultsViewportTop(),bottom=window.innerHeight;
 for(const title of $('results').querySelectorAll('button.name[data-game]')){
  const bounds=viewResult(title).getBoundingClientRect();
  if(bounds.bottom>top&&bounds.top<bottom)return Number(title.dataset.game);
 }
}
function restoreViewAnchor(){
 const id=nextViewAnchor;
 nextViewAnchor=null;
 if(id===null)return;
 const title=$('results').querySelector('button.name[data-game="'+id+'"]');
 if(!title)return;
 // Anchor the complete result, not a title below its cover or within a table row.
 const pinnedToolbarHeight=$('views').closest('.toolbar').getBoundingClientRect().height;
 const target=Math.max(0,window.scrollY+viewResult(title).getBoundingClientRect().top-pinnedToolbarHeight-8);
 const room=Math.ceil(target-(document.scrollingElement.scrollHeight-window.innerHeight));
 // A short destination page can clamp scrolling before the anchor reaches the toolbar.
 // Add only the needed space below the page, and remove it on the next results render.
 if(room>0)$('layout').style.paddingBottom=room+'px';
 if(Math.abs(target-window.scrollY)>1)window.scrollTo({top:target,behavior:'instant'});
 lastViewAnchor={id,scrollY:window.scrollY};
}
function savePreferences(){try{localStorage.setItem(preferenceKey,JSON.stringify({mode:state.mode,sort:state.sort,dir:state.dir,size:state.size,manualSize}));}catch{}}
loadPreferences();
const facetOpen=new Set(['genres','tags','controller','free']),facetQuery={},facetMore=new Set();

// Cache normalized shared search segments by actual source entry and field.
// Entries retain their own title/collection/genres and can use independent fallback fields.
const searchSegments=new Map();
function searchable(g,field){
 const source=g.metadata[field]??g.index;
 const text=effective(g.index,field);
 const key=(text===raw[source][field]?'source:'+source:'fallback:'+g.index)+':'+field;
 if(!searchSegments.has(key)){
  searchSegments.set(key,(field==='long_description'?descriptionRuns(text):text).replaceAll('|',' ').toLowerCase());
 }
 return searchSegments.get(key);
}
for(const g of data)g.search=[
 [g.name,g.type,g.collection,g.year,...g.genres,...(xboxMetadata?g.steamGenres:[]),...g.warnings].join(' ').toLowerCase(),
 ...['developer','publisher','short_description','long_description','steam_genres','steam_tags','steam_categories','content_warnings'].map(field=>searchable(g,field))
];
const groupKeys=Object.keys(groups);
function warningAgePoints(age){
 const match=String(age??'').trim().match(/^(?:PEGI\s+|Required age\s+)(\d+)\+?$/i);
 const value=match?Number(match[1]):null;
 return Number.isSafeInteger(value)&&value>0&&value<=120?value*warningAgeWeight:null;
}
// Count each detected category once, including warnings beyond the preview cap.
// Missing components contribute no points, but are not evidence of safety.
function warningScore(warnings,age){
 const unique=new Set(warnings);
 // A descriptor sets a minimum for overlapping text evidence. Never stack
 // the three Steam sexual-content tiers or duplicate existing text points.
 let categoryPoints=unique.size?[...unique].filter(label=>!steamDescriptorByLabel.has(label)).reduce((sum,label)=>sum+(warningImportance[label]??0),0):null;
 if(categoryPoints!==null){
  const families=[
   [[1,3,4],['Nudity','Sexual content']],
   [[2],['Violence','Blood / gore','Extreme violence']],
   [[5],['Mature content']]
  ];
  for(const [ids,textLabels] of families){
   const descriptorPoints=Math.max(0,...ids.map(id=>steamDescriptors[id].label).filter(label=>unique.has(label)).map(label=>warningImportance[label]));
   const textPoints=textLabels.filter(label=>unique.has(label)).reduce((sum,label)=>sum+warningImportance[label],0);
   categoryPoints+=Math.max(0,descriptorPoints-textPoints);
  }
 }
 const agePoints=warningAgePoints(age);
 return categoryPoints===null&&agePoints===null?null:(categoryPoints??0)+(agePoints??0);
}
function warningScoreDetail(g){
 const legacy=isPreview&&xboxMetadata?warningScore(warningData(existingValue(g.index,'content_warnings')).categories,
                                        existingValue(g.index,'age_rating')):null;
 const comparison=isPreview&&xboxMetadata?' · Before pilot: '+(legacy??'Unknown'):'';
 if(g.warningScore===null)return 'Unknown'+comparison;
 const categories=g.warningPoints,age=warningAgePoints(g.age);
 return g.warningScore+' (warnings: '+(categories??'unknown')+'; age: '+(age??'unknown')+')'+comparison;
}
const warningPoints=new Map();
for(const g of data){
 if(!warningPoints.has(g.warnings))warningPoints.set(g.warnings,warningScore(g.warnings));
 g.warningPoints=warningPoints.get(g.warnings);
 const age=warningAgePoints(g.age);
 g.warningScore=g.warningPoints===null&&age===null?null:(g.warningPoints??0)+(age??0);
}
for(const g of data)g.facetValues=Object.fromEntries(groupKeys.map(k=>[k,[...new Set(Array.isArray(g[k])?(g[k].length?g[k]:['Unknown']):[String(g[k])])]]));
const vals=(g,k)=>g.facetValues[k]||[];
// Warnings intersect; other multi-select facets keep their OR semantics.
function facetMatches(g,k,s){const values=vals(g,k);return k==='warnings'?[...s].every(v=>values.includes(v)):values.some(v=>s.has(v));}
const isActive=(k,v)=>!!state.filters[k]?.has(String(v));
const facetOptions=Object.fromEntries(groupKeys.map(k=>[k,[...new Set([...(k==='controller'?['full','partial','unknown']:k in fields||k==='free'||k==='soon'?['true','false','null']:[]),...data.flatMap(g=>vals(g,k))])]]));
function catalogueQuote(g,eligible=storefrontEligible){
 const legacyKind=g.raw.steam_member?'steam':g.offers[0]?.kind??'external';
 if(eligible('xbox')&&(legacyKind==='xbox'||!eligible(legacyKind)||g.price===null)){
  const xbox=xboxRecordForEntry(g.raw),point=xbox?.history.at(-1);
  if(point)return {price:point[2]/100,original:point[1]/100,discount:point[3],free:false,currency:'EUR',label:storeLabels.xbox,url:xboxStoreUrl(xbox)};
 }
 if(!eligible(legacyKind))return null;
 return {price:g.price,original:g.original,discount:g.discount,free:g.free,currency:g.raw.currency,label:entryStoreLabel(g)};
}
function rangeValue(g,k,priceEligible=storefrontEligible){
 if(k==='price'){
  if(state.mode==='prices'){const offer=bestPrice([g],priceEligible);return offer?offer.amount/100:null;}
  const quote=catalogueQuote(g,priceEligible);
  return quote?.free===true?0:quote?.currency==='EUR'?quote.price:null;
 }
 const v=g[k];
 return v===null||v===''||!Number.isFinite(Number(v))?null:Number(v);
}
function storeMatches(g){return !state.stores.size||g.storeKeys.some(k=>state.stores.has(k));}
function baseMatch(g,terms,ignoreStores=false,priceEligible=storefrontEligible){return (ignoreStores||storeMatches(g))&&terms.every(x=>g.search.some(part=>part.includes(x)))&&Object.entries(state.ranges).every(([k,r])=>{const v=rangeValue(g,k,priceEligible);return v!==null&&(r.min===null||v>=r.min)&&(r.max===null||v<=r.max)});}
function activeFacets(){return Object.entries(state.filters).filter(([,s])=>s.size);}
function searchTerms(){return state.query.toLowerCase().trim().split(/\s+/).filter(Boolean);}
function matches(g,skip){return baseMatch(g,searchTerms())&&activeFacets().every(([k,s])=>k===skip||facetMatches(g,k,s));}
function computeFacetCounts(rows,keys){
 const wanted=new Set(keys),counts=Object.fromEntries(keys.map(k=>[k,new Map()])),active=activeFacets(),terms=searchTerms();
 const allowed=rows===data?null:new Set(rows);
 for(const game of games){
  const present=Object.fromEntries(keys.map(k=>[k,new Set()]));
  for(const g of game.members){
   if((allowed&&!allowed.has(g))||!baseMatch(g,terms))continue;
   let failed=null,excluded=false;
   for(const [k,s] of active){if(facetMatches(g,k,s))continue;if(k==='warnings'||failed!==null){excluded=true;break;}failed=k;}
   if(excluded)continue;
   const targets=failed===null?keys:wanted.has(failed)?[failed]:[];
   for(const k of targets)for(const v of vals(g,k))present[k].add(v);
  }
  for(const k of keys)for(const v of present[k])counts[k].set(v,(counts[k].get(v)||0)+1);
 }
 return counts;
}
let countCacheKey='',countCache={};
function countsForOpenFacets(keys){const key=JSON.stringify([[...state.stores].sort(),state.query,state.ranges,activeFacets().map(([k,s])=>[k,[...s].sort()]).sort(),keys]);if(key!==countCacheKey){countCache=computeFacetCounts(data,keys);countCacheKey=key;}return countCache;}
function filtersVisible(){return $('filterToggle').getAttribute('aria-expanded')==='true';}

function filtered(){
 const terms=searchTerms(),active=activeFacets();
 const memberMatches=g=>baseMatch(g,terms)&&active.every(([k,s])=>facetMatches(g,k,s));
 const priceSort=state.mode==='prices'&&['price','priceUpdated'].includes(state.sort);
 return matchingGames(memberMatches).map(group=>{
  if(priceSort){
   const members=groupMembers(group.representative).filter(memberMatches);
   group.priceSort=state.sort==='price'?bestPrice(members)?.amount??null:latestPriceChange(members);
  }
  return group;
 }).sort((a,b)=>{
  const sortValue=group=>priceSort?group.priceSort:state.sort==='id'?group.newest:state.sort==='priceUpdated'?recentPriceUpdate(group.representative.raw):state.sort==='price'?rangeValue(group.representative,'price'):group.representative[state.sort];
  const g=a.representative,h=b.representative,x=sortValue(a),y=sortValue(b),tie=g.name.localeCompare(h.name)||g.id-h.id;
  if(x===null||x==='')return y===null||y===''?tie:1;if(y===null||y==='')return -1;
  return state.dir*(typeof x==='number'?x-y:String(x).localeCompare(String(y),undefined,{numeric:true}))||tie;
 }).map(group=>group.representative);
}
function filterButton(k,v,content,cls='',tip=''){v=String(v);return `<button class="${cls}" data-filter="${esc(k)}" data-value="${esc(v)}" aria-pressed="${isActive(k,v)}" aria-label="${esc(tip||`${groups[k]}: ${stateLabel(v,k)}`)}" data-tip="${esc(tip||`${groups[k]}: ${stateLabel(v,k)} · Click to filter`)}">${content}</button>`}
const missing=v=>v===null||v===undefined||v===''||String(v).toLowerCase()==='unknown'||v==='null';
function resultPill(k,v,label=v){return missing(v)?'':pill(k,v,label);}
// Use a vector rather than an emoji to keep the warning monochrome on all platforms.
function warningSymbol(label){
 const steam=steamDescriptorByLabel.get(label);
 if(label==='In-game purchases'||label==='Randomized purchases'){
  const random=label==='Randomized purchases';
  return '<svg class="warning-symbol warning-money'+(random?' warning-money-random':'')+'" viewBox="0 0 '+(random?'32':'24')+' 24" aria-hidden="true" fill="none" stroke="currentColor"><path stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" d="M12 2.5v19M19 6H9a3 3 0 0 0 0 6h6a3 3 0 0 1 0 6H5"/>'+(random?'<path stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" d="M24 7.5a3 3 0 1 1 5 2.2c-2 1.4-2.5 2.3-2.5 4M26.5 18h.01"/>':'')+'</svg>';
 }
 if(steam)return '<svg class="warning-symbol" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor">'+steam.path+'</svg>';
 return label==='Photosensitivity'?'<svg class="warning-symbol" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor"><path d="M13 2 4 14h7l-1 8 10-12h-8l1-8Z"/></svg>':esc(warningShort[label]||'!');
}
function pillClass(k,v){
 const age=k==='age'?warningAgePoints(v):null;
 return 'pill'+(k==='genres'||k==='steamGenres'?' genre':k==='type'||k==='collection'?' tier':k==='warnings'?' '+warningClass(v):age!==null?' age-rating warning-level-'+Math.round(Math.min(20,age/warningAgeWeight)*1.5):'');
}
function capabilityTone(v){return v==='true'||v==='full'?'yes':v==='partial'?'partial':v==='null'||v==='unknown'?'unknown':'no'}
function pill(k,v,label=v){return filterButton(k,v,k==='warnings'&&(v==='Photosensitivity'||v==='In-game purchases'||v==='Randomized purchases'||steamDescriptorByLabel.has(v))&&label===warningShort[v]?warningSymbol(v):k==='warnings'&&steamDescriptorByLabel.has(v)?warningSymbol(v)+' '+esc(label):esc(label),pillClass(k,v),`${groups[k]}: ${stateLabel(String(v),k)}${k==='warnings'?' · Display priority '+(warningImportance[v]??0)+'/30':''} · Click to filter`)}
const tableCapabilityKeys=['controller','single','multi','coop','pvp'];
function flags(g,detail=false,tableMode=false){const entries=tableMode?tableCapabilityKeys.map(k=>[k,fields[k]]):Object.entries(fields);return `<div class="${detail?'detail-flags':'features'}">${entries.map(([k,[label,ico]])=>{let v=String(g[k]);if(!detail&&missing(v))return '';let style=capabilityTone(v);let suffix=v==='partial'?'<sup>P</sup>':style==='unknown'?'<sup>?</sup>':'';return filterButton(k,v,icon(ico)+suffix+(detail?`<span>${esc(label)} · ${esc(stateLabel(v,k))}</span>`:''),`feature ${style}`,`${label}: ${stateLabel(v,k)} · Click to filter`) }).join('')}</div>`}
function safeUrl(v){try{const u=new URL(v);return ['https:','http:'].includes(u.protocol)?u.href:''}catch{return ''}}
function cover(g){const u=safeUrl(value(g,'cover_image'));return `<button class="cover" data-game="${g.id}" aria-label="Open ${esc(g.name)} details" data-tip="Open game details"><span class="placeholder">${esc(g.name)}<br>Cover unavailable</span>${u?`<img src="${esc(u)}" alt="" loading="lazy" decoding="async">`:''}</button>`}
function storeIdentity(url){
 const host=new URL(url).hostname.toLowerCase(),matches=domain=>host===domain||host.endsWith('.'+domain);
 if(matches('steampowered.com'))return ['Steam','steam'];
 if(matches('xbox.com')||matches('microsoft.com'))return ['Xbox / Microsoft Store','xbox'];
 if(matches('epicgames.com'))return ['Epic Games Store','epic'];
 if(matches('gog.com'))return ['GOG','gog'];
 if(matches('ubisoft.com'))return ['Ubisoft','ubi'];
 if(matches('ea.com'))return ['EA','ea'];
 if(matches('battle.net')||matches('blizzard.com'))return ['Battle.net','bnet'];
 if(matches('playstation.com'))return ['PlayStation Store','ps'];
 if(matches('rockstargames.com'))return ['Rockstar Games','rstar'];
 return [host,'external'];
}
function storeSymbol(kind){
 if(kind==='steam')return '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="16.5" cy="7.5" r="4.3"/><circle cx="16.5" cy="7.5" r="2"/><circle cx="6.4" cy="16.4" r="3.1"/><path d="m8 13.6 4.7-5.2m-4.1 10.1 8.5-6.7M3.3 15.4 1 14.5m4.7 2.2 2.5 1.1"/></svg>';
 if(kind==='xbox')return '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M5.5 5.5c4.2 1.6 8.7 5.6 13 13M18.5 5.5c-4.2 1.6-8.7 5.6-13 13"/></svg>';
 const labels={epic:'EP',gog:'GOG',ubi:'U',ea:'EA',bnet:'BN',ps:'PS',rstar:'R★'};
 return labels[kind]?'<span class="store-monogram" aria-hidden="true">'+labels[kind]+'</span>':icon('external');
}
// Launch-platform metadata is independent of purchase offers; legacy data retains its fallback.
function storeOffers(g){
 let offers=split(g.raw.store_url).map(safeUrl).filter(Boolean).map(url=>{
  const [label,kind]=storeIdentity(url);return {entry:g,label,kind,url};
 });
 const recovered=recoveredSteam(g.raw);
 if(recovered)offers.push({entry:g,label:'Steam (recovered link)',kind:'steam',url:'https://store.steampowered.com/app/'+recovered+'/'});
 const xbox=xboxRecordForEntry(g.raw);
 const verifiedUrl=xboxStoreUrl(xbox);
 if(verifiedUrl){
  const first=offers.findIndex(o=>o.kind==='xbox');
  const offer={entry:g,label:storeLabels.xbox,kind:'xbox',url:verifiedUrl};
  if(first<0)offers.push(offer);
  else if(xbox.history.length){
   // A saved source link can point to another edition. Display the priced offer.
   offers=offers.flatMap((o,i)=>o.kind!=='xbox'?[o]:i===first?[offer]:[]);
  }
 }
 const suffix=g.name.match(/[([]([^()[\]]+)[)\]]\s*$/)?.[1]?.toLowerCase().trim();
 const known={'xbox':['Xbox / Microsoft Store','xbox'],'microsoft store':['Xbox / Microsoft Store','xbox'],'windows store':['Xbox / Microsoft Store','xbox'],'epic':['Epic Games Store','epic'],'epic games':['Epic Games Store','epic'],'epic games store':['Epic Games Store','epic'],'steam':['Steam','steam'],'gog':['GOG','gog'],'ubisoft':['Ubisoft','ubi'],'ubisoft connect':['Ubisoft','ubi'],'uplay':['Ubisoft','ubi'],'ea':['EA','ea'],'ea app':['EA','ea'],'origin':['EA','ea'],'battle.net':['Battle.net','bnet'],'battlenet':['Battle.net','bnet'],'rockstar':['Rockstar Games','rstar'],'rockstar games':['Rockstar Games','rstar'],'playstation':['PlayStation Store','ps'],'fanatical':['Fanatical','external'],'wargaming.net':['Wargaming.net','wargaming'],'wargaming':['Wargaming.net','wargaming']};
 const platforms=split(Object.hasOwn(payload.launch_platforms||{},g.raw.boosteroid_id)?payload.launch_platforms[g.raw.boosteroid_id]:'');
 for(const name of platforms){
  const [label,kind]=Object.hasOwn(known,name.toLowerCase())?known[name.toLowerCase()]:[name,'external'];
  if(!offers.some(o=>kind==='external'?o.label===label:o.kind===kind))offers.push({entry:g,label,kind,url:''});
 }
 if(offers.length)return offers;
 const [label,kind]=g.raw.steam_member?['Steam','steam']:(Object.hasOwn(known,suffix)?known[suffix]:['Store unknown','external']);
 return [{entry:g,label,kind,url:''}];
}
// Store filters use the same source-backed identity as the icons. Steam membership
// stays authoritative for the Steam-only selection; no inferred Steam membership.
const storeLabels={steam:'Steam',epic:'Epic Games Store',xbox:'Xbox / Microsoft Store',bnet:'Battle.net',rstar:'Rockstar Games',ubi:'Ubisoft',gog:'GOG',ea:'EA',ps:'PlayStation Store',wargaming:'Wargaming.net',other:'Other / Unknown'};
for(const g of data){
 g.offers=storeOffers(g);
 const keys=g.offers.map(o=>o.kind==='external'?'other':o.kind).filter(k=>k!=='steam'||g.raw.steam_member);
 if(g.raw.steam_member)keys.push('steam');
 g.storeKeys=[...new Set(keys.length?keys:['other'])];
}
const storeKeys=Object.keys(storeLabels).filter(k=>data.some(g=>g.storeKeys.includes(k)));
function storeCounts(){
 const counts=new Map(storeKeys.map(k=>[k,0])),terms=searchTerms(),active=activeFacets();
 for(const game of games){
  const present=new Set();
  for(const g of game.members){
   if(!active.every(([k,s])=>facetMatches(g,k,s)))continue;
   if(state.ranges.price){
    for(const k of g.storeKeys)if(baseMatch(g,terms,true,kind=>(kind==='external'?'other':kind)===k))present.add(k);
   }else if(baseMatch(g,terms,true))for(const k of g.storeKeys)present.add(k);
  }
  for(const k of present)counts.set(k,(counts.get(k)||0)+1);
 }
 return counts;
}
function setStoreSelected(key,checked){
 if(!storeKeys.includes(key))return false;
 if(checked)state.stores.add(key);else state.stores.delete(key);
 state.page=1;return true;
}
function storeFilterMarkup(){
 const counts=storeCounts();
 return storeKeys.map(k=>'<label class="store-choice"><input type="checkbox" data-store-choice="'+k+'" '+(state.stores.has(k)?'checked':'')+'><span>'+esc(storeLabels[k])+'</span><span class="store-count">'+counts.get(k)+'</span></label>').join('');
}
function updateStoreHeader(){
 const selected=[...state.stores];
 const label=selected.length?selected.map(k=>storeLabels[k]).join(', '):'All storefronts';
 const toggle=$('storeToggle');
 const wide=selected.length===0?'Stores: All':selected.length===1?storeLabels[selected[0]]:'Stores: '+selected.length;
 const compact=selected.length===0?'All':selected.length===1?storeSymbol(selected[0]):'<span class="store-count-long">'+selected.length+' stores</span><span class="store-count-short">'+selected.length+'</span>';
 const chevron='<span aria-hidden="true"> ▾</span>';
 toggle.innerHTML='<span class="store-toggle-wide">'+esc(wide)+chevron+'</span><span class="store-toggle-compact">'+compact+chevron+'</span>';
 toggle.title=label;
 toggle.setAttribute('aria-label','Storefronts: '+label);
 if(!$('storeOptions').hidden){
  const focused=document.activeElement?.dataset?.storeChoice;
  $('storeChoices').innerHTML=storeFilterMarkup();
  if(focused)$('storeChoices').querySelector('[data-store-choice="'+focused+'"]')?.focus({preventScroll:true});
 }
}
function setStoreDropdown(open,restoreFocus=false){
 $('storeOptions').hidden=!open;
 $('storeToggle').setAttribute('aria-expanded',String(open));
 if(open)updateStoreHeader();
 else if(restoreFocus)$('storeToggle').focus();
}
function offerIcon(offer){
 const {entry,label,kind,url,priceSource}=offer;
 const tip=(url?'Open '+label+' in a new tab':label+' · View entry (store link unavailable)')+(priceSource?' · Source of displayed price':'');
 const attrs=' class="external store-link store-'+kind+(priceSource?' prices-store-source':'')+'" aria-label="'+esc(tip+' for '+entry.name)+'" data-tip="'+esc(tip)+'" title="'+esc(tip)+'"';
 return url?'<a'+attrs+' href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+storeSymbol(kind)+'</a>':'<button'+attrs+' data-game="'+entry.id+'">'+storeSymbol(kind)+'</button>';
}
function storeLink(g){return g.offers.map(offerIcon).join('');}
function groupStoreLinks(g){
 const offers=new Map();
 for(const member of groupMembers(g))for(const offer of member.offers){
  const key=offer.kind==='external'?offer.label:offer.kind;
  const old=offers.get(key);
  if(!old||(!old.url&&offer.url))offers.set(key,offer);
 }
 const quote=catalogueQuote(g);
 if(quote?.url)offers.set('xbox',{entry:g,kind:'xbox',label:quote.label,url:quote.url});
 const sorted=[...offers.values()].sort((a,b)=>Number(b.kind==='steam')-Number(a.kind==='steam')||a.label.localeCompare(b.label));
 return sorted.length?'<span class="store-links" aria-label="Available storefront entries">'+sorted.map(offerIcon).join('')+'</span>':'';
}
function entryStoreLabel(g){return [...new Set(g.offers.map(offer=>offer.label))].join(' / ');}
function displayPrice(g,dense=false,hideSource=false){
 const quote=catalogueQuote(g);
 if(!quote||(quote.price===null&&quote.free!==true))return '';
 const markup=price(g,false,quote);
 if(!siblings(g).length||quote.label==='Store unknown')return markup;
 const label=esc(quote.label),tip='Price and offer metadata for '+label+' only';
 if(hideSource)return markup.replace('<div class="price-row">','<div class="price-row" role="group" aria-label="'+tip+'" data-tip="'+tip+'" title="'+tip+'">');
 const source='<small class="offer-source" title="'+tip+'">'+label+'</small>';
 return dense?'<div class="compact-offer-price" role="group" aria-label="'+tip+'" data-tip="'+tip+'" title="'+tip+'">'+markup+source+'</div>':markup+source;
}
function previewControl(g){return safeUrl(value(g,'cover_image'))?`<button class="preview-control" data-preview="${g.id}" aria-label="Preview cover for ${esc(g.name)}" aria-expanded="false">${icon('image')}</button>` :''}
function money(g,n,currency=g.raw.currency){if(n===null)return '—';try{return currency?new Intl.NumberFormat('en-IE',{style:'currency',currency}).format(n):String(n)}catch{return `${n} ${currency}`}}
function price(g,detail=false,quote=catalogueQuote(g)){
 const {price:amount=null,original=null,discount=null,free=false,currency=''}=quote??{};
 const sale=discount!==null&&discount>0&&original!==null;
 return `<div class="price-row">${free===true?filterButton('free','true','FREE','pill free','Free game · Click to filter'):amount===null?'<span class="muted">Price unavailable</span>':`<span class="price-now" aria-label="Current price">${esc(money(g,amount,currency))}</span>`}${(sale||detail&&original!==null)?`<${sale?'s':'span'} class="price-original">${esc(money(g,original,currency))}</${sale?'s':'span'}>`:''}${discount!==null&&discount>0?`<span class="discount">−${esc(discount)}%</span>`:''}</div>`;
}
// Descriptor IDs remain in warningText for classification, not visible prose.
function visibleWarningText(parts){
 let descriptorTail=false;
 return parts.filter(part=>{
  const text=part.trim();
  if(/^Steam content descriptor IDs:/i.test(text)){descriptorTail=true;return false;}
  if(descriptorTail&&/^\d+(?:\s*[, ]\s*\d+)*$/.test(text))return false;
  descriptorTail=false;
  return true;
 });
}
function warn(g,detail=false){
 const notes=detail?visibleWarningText(g.warningText).map(v=>'<p class="detail-warning">'+esc(v)+'</p>').join(''):'';
 if(!g.warnings.length)return '<span class="muted" aria-label="Content warnings unknown">Unknown</span>'+notes;
 const labels=g.warnings.map(v=>pill('warnings',v)).join('');
 return detail?'<div class="pills">'+labels+'</div>'+notes:labels;
}
const displayGenreCollator=new Intl.Collator('en',{numeric:true});
function displayFacetValues(g,k){
 return k==='genres'?[...g.genres].sort((a,b)=>displayGenreCollator.compare(a,b)||(a<b?-1:a>b?1:0)):g[k];
}
function listPills(g,k,limit=Infinity,detail=false){const values=displayFacetValues(g,k),a=detail?values:values.filter(v=>!missing(v));if(!a.length)return detail?'<span class="muted">—</span>':'';return a.slice(0,limit).map(v=>pill(k,v)).join('')+(a.length>limit?`<button class="pill" data-game="${g.id}" data-tip="Open complete list">+${a.length-limit}</button>`:'')}
// Compact acquisition status, not a live Boosteroid playability indicator.
const availabilityIcons={
 'Offer available':['yes','<path d="m5 12 4 4L19 6"/>'],
 'coming_soon':['pending','<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'],
 'no_offer':['no','<path d="M6 6l12 12M18 6 6 18"/>'],
 'delisted':['no','<path d="M6 6l12 12M18 6 6 18"/>'],
 'unlisted':['no','<path d="M6 6l12 12M18 6 6 18"/>'],
 'check_package':['pending','<path d="M3 7l9-4 9 4v10l-9 4-9-4Z M3 7l9 4 9-4 M12 11v10"/>'],
 'requires_base':['pending','<path d="M3 7l9-4 9 4v10l-9 4-9-4Z M3 7l9 4 9-4 M12 11v10"/>'],
 'invite_only':['pending','<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4"/>'],
 'ea_play':['pending','<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4"/>']
};
function availabilityBadge(g){
 const value=String(g.availability),unknown=missing(g.availability)||value.toLowerCase().startsWith('unknown_');
 let key='availability',v=value;
 if(unknown){if(g.soon!==true||g.metadata?.coming_soon!==undefined)return '';key='soon';v='true';}
 const label=key==='soon'?'Coming soon':availabilityLabel(value);
 const [tone,shape]=key==='soon'?availabilityIcons.coming_soon:Object.hasOwn(availabilityIcons,value)?availabilityIcons[value]:['pending','<circle cx="12" cy="12" r="9"/><path d="M12 8v5m0 3h.01"/>'];
 return filterButton(key,v,'<svg viewBox="0 0 24 24" aria-hidden="true">'+shape+'</svg>','pill availability-icon availability-'+tone,'Offer status: '+label+' · Click to filter');
}
function status(g,detail=false){
 if(!detail)return '<div class="pills">'+availabilityBadge(g)+'</div>';
 return `<div class="pills">${pill('type',g.type)}${pill('collection',g.collection)}${pill('availability',g.availability,availabilityLabel(g.availability))}${g.soon===true?pill('soon','true','Coming soon'):g.soon===null?pill('soon','null','Release ?'):''}</div>`;
}
function rating(g){return g.rating===null?'':`<span class="rating" data-tip="Steam-sourced Metacritic score" title="Steam-sourced Metacritic score">${esc(g.rating)}/100</span>`}
function release(g){const t=value(g,'release_date');const m=t.match(/\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b/i);const names=['January','February','March','April','May','June','July','August','September','October','November','December'];const full=m?names.find(n=>n.toLowerCase().startsWith(m[0].slice(0,3).toLowerCase())):'';return [full,g.year].filter(Boolean).join(' ')||'—'}
function name(g,label=g.name){return `<button class="name" data-game="${g.id}" aria-label="${esc('Open '+label+' details')}" data-tip="${esc(label+' · Open details')}" title="${esc(label)}">${esc(label)}</button>`}
function pricesGameName(g){return siblings(g).length?g.name.replace(/\s*\((?:Steam|Xbox)\)\s*$/i,''):g.name;}
// Keep lower-priority descriptors in details and facets, not result badges.
const listingWarnings=g=>g.warnings.filter(v=>(warningImportance[v]??0)>1).sort((a,b)=>(warningRank.get(a)??Infinity)-(warningRank.get(b)??Infinity));
function cardWarnings(g,limit,short=false){const visible=listingWarnings(g);if(!visible.length)return '';return visible.slice(0,limit).map(v=>pill('warnings',v,short?(warningShort[v]||'!'):v)).join('')+(visible.length>limit?`<button class="pill more-pill" data-game="${g.id}" aria-label="View all content warnings" data-tip="Open all content warnings">+${visible.length-limit}</button>`:'');}
// Deduplicate presentation only. Keep the chosen pill's original facet/value;
// all source values, including duplicate labels, remain in filters and details.
function cardMetadata(g,limit=2){
 const key=v=>String(v).trim().toLowerCase();
 const genres=new Map(),tags=new Map();
 for(const k of ['genres','steamGenres']){
  for(const v of displayFacetValues(g,k)){
   if(missing(v))continue;
   const id=key(v),previous=genres.get(id);
   if(!previous||(!isActive(previous[0],previous[1])&&isActive(k,v)))genres.set(id,[k,v]);
  }
 }
 for(const v of g.tags){
  if(missing(v))continue;
  const id=key(v),previous=tags.get(id);
  if(!genres.has(id)&&(!previous||(!isActive(previous[0],previous[1])&&isActive('tags',v))))tags.set(id,['tags',v]);
 }
 const row=(entries,label)=>{
  const all=[...entries.values()],shown=all.slice(0,limit);
  return shown.map(([k,v])=>pill(k,v)).join('')+(all.length>shown.length?`<button class="pill more-pill" data-game="${g.id}" aria-label="View all ${label}" data-tip="Open all ${label}">+${all.length-shown.length}</button>`:'');
 };
 return {genres:row(genres,'genres'),tags:row(tags,'tags')};
}
function cardCover(g){return `<div class="card-cover">${cover(g)}<div class="card-store-overlay">${groupStoreLinks(g)}</div></div>`;}
function compactCard(g){
 const metadata=cardMetadata(g);
 return `<article class="game">${cardCover(g)}<div class="body"><div class="heading">${name(g)}</div><div class="compact-price-slot">${displayPrice(g,false,true)}</div><div class="pills card-genres compact-metadata-row" aria-label="Genres">${metadata.genres}</div><div class="pills card-tags compact-metadata-row" aria-label="Tags">${metadata.tags}</div><div class="pills card-warnings compact-metadata-row" aria-label="Content warnings">${cardWarnings(g,4,true)}</div></div></article>`;
}
function card(g){
 if(state.mode==='compact')return compactCard(g);
 const metadata=cardMetadata(g,5);
 return `<article class="game">${cardCover(g)}<div class="body"><div class="heading">${name(g)}</div><div class="regular-price-slot"><div class="card-price">${displayPrice(g,false,true)}</div>${availabilityBadge(g)}</div><div class="meta">${g.year?`<span>${esc(g.year)}</span>`:''}${rating(g)}${g.recommendations===null?'':`<span data-tip="Steam recommendations" title="Steam recommendations">${g.recommendations} rec.</span>`}${resultPill('age',g.age)}</div><div class="pills card-genres regular-metadata-row" aria-label="Genres">${metadata.genres}</div><div class="pills card-tags regular-metadata-row" aria-label="Tags">${metadata.tags}</div><div class="pills card-warnings regular-metadata-row" aria-label="Content warnings">${cardWarnings(g,9,true)}</div><p class="description-preview">${esc(value(g,'short_description')||'')}</p>${flags(g)}</div></article>`;
}
function tableMetadata(g,dense){
  const boosteroid=displayFacetValues(g,'genres');
  const entries=[...boosteroid.map(v=>['genres',v]),...g.steamGenres.map(v=>['steamGenres',v]),...g.tags.map(v=>['tags',v])];
  if(!entries.length)return '';
  // Keep the preview representative of both genre and tag dimensions.
  const selected=[];
  if(boosteroid.length)selected.push(['genres',boosteroid[0]]);
  else if(g.steamGenres.length)selected.push(['steamGenres',g.steamGenres[0]]);
  if(!dense&&g.tags.length)selected.push(['tags',g.tags[0]]);
  if(!selected.length)selected.push(entries[0]);
  const remaining=entries.length-selected.length;
  return selected.map(([k,v])=>pill(k,v)).join('')+(remaining>0?`<button class="pill more-pill" data-game="${g.id}" aria-label="View ${remaining} more genres and tags" data-tip="Open all genres and tags">+${remaining}</button>`:'');
}
function tableWarnings(g){const limit=10;const visible=listingWarnings(g);if(!visible.length)return '';return visible.slice(0,limit).map(v=>pill('warnings',v,warningShort[v]||'!')).join('')+(visible.length>limit?`<button class="pill more-pill" data-game="${g.id}" aria-label="View all content warnings" data-tip="Open all content warnings">+${visible.length-limit}</button>`:'');}
// Keep the full source rating in the filter value and tooltip, not the cell label.
function tableAge(g){
 if(missing(g.age))return '';
 const match=String(g.age).match(/^(?:PEGI\s+|Required age\s+)?(\d+)\+?$/i);
 return '<span class="table-age">'+pill('age',g.age,match?match[1]:g.age)+'</span>';
}
function table(items){
  const cols=[['name','Game'],['price','Price'],['year','Year'],['rating','Score'],['recommendations','Recs.'],['dlc','DLC']];
  const dense=state.mode==='dense';
  const heading=([k,label])=>`<th class="col-${k}" scope="col" aria-sort="${state.sort===k?(state.dir===1?'ascending':'descending'):'none'}"><button class="${state.sort===k?'sorted':''}" data-sort="${k}" data-tip="Sort by ${label}"><span>${label}</span><span class="sort-arrow">${state.sort===k?(state.dir===1?'↑':'↓'):'↕'}</span></button></th>`;
  return `<div class="tablebox ${dense?'dense':''}"><p class="table-note">${dense?'Compact table':'Table'} · Open a game for all fields. Tables show five key capabilities; secondary columns adapt to available width.</p><table><thead><tr>${cols.slice(0,2).map(heading).join('')}<th class="col-stores" scope="col">Stores</th>${cols.slice(2).map(heading).join('')}<th class="col-availability" scope="col" aria-label="Offer availability" title="Offer availability">Avail.</th><th class="col-metadata">Genres / tags</th><th class="col-warnings"><span class="warning-heading">Age / warnings</span></th><th class="col-capabilities">Capabilities</th></tr></thead><tbody>${items.map(g=>`<tr><td class="col-name"><div class="table-game">${dense?previewControl(g):cover(g)}<div class="table-game-info">${name(g)}</div></div></td><td class="col-price">${displayPrice(g,dense)}</td><td class="col-stores">${groupStoreLinks(g)}</td><td class="col-year">${esc(g.year||'')}</td><td class="col-rating">${rating(g)}</td><td class="col-recommendations">${g.recommendations===null?'':`<span title="Steam recommendations" data-tip="Steam recommendations">${g.recommendations}</span>`}</td><td class="col-dlc">${g.dlc??''}</td><td class="col-availability">${availabilityBadge(g)}</td><td class="col-metadata"><div class="pills table-metadata">${tableMetadata(g,dense)}</div></td><td class="col-warnings"><div class="pills table-warnings">${tableAge(g)}${tableWarnings(g)}</div></td><td class="col-capabilities">${flags(g,false,true)}</td></tr>`).join('')}</tbody></table></div>`;
}
function facets(){
 const keys=groupKeys.filter(k=>facetOpen.has(k)),counts=countsForOpenFacets(keys);
 return groupKeys.map(k=>{
 const label=groups[k],open=facetOpen.has(k),selected=state.filters[k]?.size||0;
 const header=`<button class="facet-heading" data-facet-toggle="${k}" aria-expanded="${open}" aria-controls="facet-${k}"><span>${esc(label)}${selected?' ('+selected+')':''}</span><span aria-hidden="true">${open?'−':'+'}</span></button>`;
 if(!open)return '<section class="group">'+header+'<div hidden id="facet-'+k+'"></div></section>';
 const query=(facetQuery[k]||'').toLowerCase(),counter=counts[k],count=v=>counter.get(v)||0;
 const sorted=facetOptions[k].filter(v=>isActive(k,v)||stateLabel(v,k).toLowerCase().includes(query)).sort((a,b)=>Number(isActive(k,b))-Number(isActive(k,a))||count(b)-count(a)||stateLabel(a,k).localeCompare(stateLabel(b,k)));
 const limit=facetMore.has(k)||query?Math.max(100,selected):Math.max(12,selected),shown=sorted.slice(0,limit);
 const search=facetOptions[k].length>12?`<input class="facet-search" data-facet-search="${k}" type="search" aria-label="Search ${esc(label)}" placeholder="Search ${esc(label.toLowerCase())}" value="${esc(facetQuery[k]||'')}">`:'';
 const options=shown.map(v=>{const n=count(v),active=isActive(k,v);return `<button class="facet" data-filter="${k}" data-value="${esc(v)}" aria-pressed="${active}" ${n===0&&!active?'disabled':''}><span class="check">${active?'✓':''}</span><span>${esc(stateLabel(v,k))}</span><span class="count">${n}</span></button>`;}).join('');
 const more=sorted.length>shown.length?(query||facetMore.has(k)?'<p class="muted facet-hint">Refine your search to see more values.</p>':`<button class="facet-more" data-facet-more="${k}">Show more (${sorted.length-shown.length})</button>`):'';
 return `<section class="group">${header}<div id="facet-${k}">${k==='warnings'?'<p class="muted facet-hint">Match all selected warnings (AND).</p>':''}${search}${options||'<p class="muted facet-hint">No matching values</p>'}${more}${facetMore.has(k)&&!query?`<button class="facet-more" data-facet-more="${k}">Show fewer</button>`:''}</div></section>`;
 }).join('');
}
function refreshFacets(){if(!filtersVisible())return;const active=document.activeElement,field=active?.dataset?.facetSearch,toggle=active?.dataset?.facetToggle,more=active?.dataset?.facetMore,filter=active?.closest?.('#facets')&&active?.dataset?.filter,value=active?.dataset?.value;$('facets').innerHTML=facets();const next=[...$('facets').querySelectorAll('input,button')].find(el=>field?el.dataset.facetSearch===field:toggle?el.dataset.facetToggle===toggle:more?el.dataset.facetMore===more:filter?el.dataset.filter===filter&&el.dataset.value===value:false);if(next){next.focus({preventScroll:true});if(field&&next.setSelectionRange)try{next.setSelectionRange(next.value.length,next.value.length)}catch{}}}
function initRanges(){$('ranges').innerHTML=Object.entries(rangeFields).map(([k,[label,step]])=>`<fieldset class="range-group"><legend>${label}</legend><div class="range-inputs"><label>Min<input type="number" step="${step}" min="0" ${k==='rating'?'max="100"':''} data-range="${k}" data-bound="min" aria-describedby="range-error-${k}" placeholder="Any"></label><label>Max<input type="number" step="${step}" min="0" ${k==='rating'?'max="100"':''} data-range="${k}" data-bound="max" aria-describedby="range-error-${k}" placeholder="Any"></label></div><small class="range-error" id="range-error-${k}" aria-live="polite"></small></fieldset>`).join('')+'<p class="muted facet-hint">Unknown values are excluded only when a range is active. Free games count as €0.</p>';}
function syncRanges(key=null){
 for(const input of $('ranges').querySelectorAll('input')){
  if(key!==null&&input.dataset.range!==key)continue;
  input.value=state.ranges[input.dataset.range]?.[input.dataset.bound]??'';
  input.removeAttribute('aria-invalid');
 }
 for(const k of Object.keys(rangeFields))if(key===null||key===k)$('range-error-'+k).textContent='';
}
// The last valid range remains the only source for predicates, counts and chips.
function changeRange(input){
 const k=input.dataset.range,controls=[...$('ranges').querySelectorAll('input')].filter(el=>el.dataset.range===k);
 const values=Object.fromEntries(controls.map(el=>[el.dataset.bound,el.value===''?null:Number(el.value)]));
 let error='';
 if(controls.some(el=>!el.validity.valid)||Object.values(values).some(v=>v!==null&&!Number.isFinite(v)))error='Enter valid numbers within the allowed bounds.';
 else if(values.min!==null&&values.max!==null&&values.min>values.max)error='Minimum must not exceed maximum.';
 for(const el of controls){if(error)el.setAttribute('aria-invalid','true');else el.removeAttribute('aria-invalid');}
 const message=$('range-error-'+k);
 const feedback=error?error+(state.ranges[k]?' Previous valid range remains active.':' No range applied.'):'';
 if(message.textContent!==feedback)message.textContent=feedback;
 if(error)return;
 const previous=state.ranges[k];
 if((previous?.min??null)===values.min&&(previous?.max??null)===values.max)return;
 if(values.min===null&&values.max===null)delete state.ranges[k];else state.ranges[k]=values;
 state.page=1;schedule();
}
// Removal chips reuse listing palette classes; category names remain explicit.
function activeFilterChip(k,v){
 const label=groups[k]+': '+stateLabel(v,k);
 let cls=pillClass(k,v);
 if(Object.hasOwn(fields,k))cls='feature '+capabilityTone(v);
 else if(k==='availability'&&!missing(v)&&!String(v).toLowerCase().startsWith('unknown_'))cls='pill availability-'+(Object.hasOwn(availabilityIcons,v)?availabilityIcons[v][0]:'pending');
 else if(k==='soon'&&v==='true')cls='pill availability-pending';
 const symbol=k==='warnings'&&(v==='Photosensitivity'||steamDescriptorByLabel.has(v))?warningSymbol(v)+' ':'';
 return `<button class="${cls} active-filter-chip" data-filter="${esc(k)}" data-value="${esc(v)}" aria-label="Remove ${esc(label)}" data-tip="${esc(label+' · Remove filter')}">${symbol}${esc(label)} ×</button>`;
}
function activeStoreChip(k){
 return `<button class="external store-link store-${esc(k)} active-filter-chip" data-remove-store="${esc(k)}" aria-label="Remove ${esc(storeLabels[k])}">Store: ${esc(storeLabels[k])} ×</button>`;
}
function rangeChips(){return Object.entries(state.ranges).map(([k,r])=>`<button data-remove-range="${k}" aria-label="Remove ${rangeFields[k][0]} range">${rangeFields[k][0]}: ${r.min??'Any'}–${r.max??'Any'} ×</button>`).join('');}

function pages(n){let total=Math.max(1,Math.ceil(n/state.size));let btn=(p,t,disabled=false,active=false)=>`<button data-page="${p}" ${disabled?'disabled':''} ${active?'aria-current="page" class="active"':''}>${t}</button>`;let ns=total<=7?Array.from({length:total},(_,i)=>i+1):[...new Set([1,Math.max(2,state.page-1),state.page,Math.min(total-1,state.page+1),total])].sort((a,b)=>a-b);return btn(1,'«',state.page===1)+btn(state.page-1,'‹',state.page===1)+ns.map(p=>btn(p,p,false,p===state.page)).join('')+btn(state.page+1,'›',state.page===total)+btn(total,'»',state.page===total)+`<span class="pageinfo">Page ${state.page} of ${total}</span>`}
let frame=0,announce='';function schedule(message=''){if(message)announce=message;if(frame)return;frame=requestAnimationFrame(()=>{frame=0;render();if(announce){toast(announce);announce=''}})}
function restoreControl(desc){if(!desc)return;let el=[...document.querySelectorAll('button[data-filter]')].find(b=>b.dataset.filter===desc.k&&b.dataset.value===desc.v&&b.closest(desc.zone));if(el)el.focus({preventScroll:true})}
function render(){hidePreview();lastViewAnchor=null;$('layout').style.paddingBottom='';let focused=document.activeElement;const pageNav=focused?.closest?.('#paginationTop,#pagination')?.id;let f=focused?.dataset?.filter?{k:focused.dataset.filter,v:focused.dataset.value,zone:focused.closest('#detail')?'#detail':focused.closest('#sidebar')?'#sidebar':'#results'}:null;const items=filtered(),total=Math.max(1,Math.ceil(items.length/state.size));state.page=Math.max(1,Math.min(state.page,total));const start=(state.page-1)*state.size, visible=items.slice(start,start+state.size);$('resultCount').textContent=`${items.length} of ${games.filter(game=>game.members.some(storeMatches)).length} games${items.length?` · ${start+1}–${start+visible.length}`:''}`;$('results').innerHTML=visible.length?(state.mode==='prices'?pricesTable(visible):state.mode==='table'||state.mode==='dense'?table(visible):`<div class="grid ${state.mode==='compact'?'compact':''}">${visible.map(card).join('')}</div>`):'<div class="empty"><h2>No matching games</h2><p class="muted">Try removing a filter or changing your search.</p><button data-reset>Reset filters</button></div>';refreshFacets();updateStoreHeader();$('pagination').innerHTML=pages(items.length);$('paginationTop').innerHTML=$('pagination').innerHTML;$('activeFilters').innerHTML=Object.entries(state.filters).flatMap(([k,s])=>[...s].map(v=>activeFilterChip(k,v))).join('')+rangeChips()+[...state.stores].map(activeStoreChip).join('')+((state.stores.size||Object.values(state.filters).some(s=>s.size)||Object.keys(state.ranges).length)?'<button data-reset>Clear all</button>':'');$('direction').textContent=state.dir===1?'↑':'↓';$('direction').disabled=state.sort==='id';$('direction').title=state.sort==='id'?'New first always uses descending Boosteroid IDs':'Toggle sort direction';$('sort').value=state.sort;$('pageSize').value=String(state.size);$('views').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mode===state.mode));$('applyDrawer').textContent=`Show ${items.length} games`;if(currentDetail&&$('detail').open)renderDetail(currentDetail);restoreControl(f);if(pageNav){const activePage=$(pageNav).querySelector('[aria-current="page"]');if(activePage)activePage.focus({preventScroll:true});}restoreViewAnchor();savePreferences()}
function toggleFilter(k,v){let s=state.filters[k]??=new Set();let add=!s.has(v);add?s.add(v):s.delete(v);state.page=1;schedule(`${add?'Added':'Removed'} filter: ${groups[k]} · ${stateLabel(v,k)}`)}
function reset(){state.stores.clear();state.filters={};state.ranges={};state.query='';$('search').value='';state.page=1;syncRanges();schedule('Filters cleared')}
function setSort(k){if(k==='id'){state.sort=k;state.dir=-1}else if(state.sort===k)state.dir*=-1;else{state.sort=k;state.dir=['rating','year','recommendations','dlc','warningScore','priceUpdated'].includes(k)?-1:1}state.page=1;schedule()}
function relatedEntries(g,members=groupMembers(g)){
 return '<div class="related-entries">'+members.map(other=>{
  const priceView=state.mode==='prices';
  const winning=priceView?bestPrice([other]):null,snapshot=catalogueQuote(other,()=>true);
  const amount=priceView?(winning?(winning.free?'FREE':historyMoney.format(winning.amount/100)):'Price unavailable'):
   snapshot?.free===true?'FREE':snapshot?.price==null?'Price unavailable':money(other,snapshot.price,snapshot.currency);
  const links=priceView?other.offers.filter(o=>storefrontEligible(o.kind)).map(o=>offerIcon(winning?.kind===o.kind?winning:o)).join(''):storeLink(other);
  const label=priceView?other.offers.filter(o=>storefrontEligible(o.kind)).map(o=>o.label).join(' / '):entryStoreLabel(other);
  return `<div class="related-entry"><button class="name" data-game="${other.id}" ${other.id===g.id?'aria-current="true"':''}>${esc(label)} · #${other.id}</button><span class="muted">${esc(other.name)}</span><span>${esc(amount)}</span>${links}</div>`;
 }).join('')+'</div>';
}
const historyMoney=new Intl.NumberFormat('en-IE',{style:'currency',currency:'EUR'});
const historyDate=new Intl.DateTimeFormat('en-GB',{year:'numeric',month:'short',day:'numeric',timeZone:'UTC'});
const chartDate=new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',timeZone:'UTC'});
const noPriceHistory='<span class="price-missing history-missing" role="img" aria-label="No price history in this period"></span>';
function quoteLabel(p){return p[4]?'Free to play':historyMoney.format(p[2]/100);}
function dailyQuotes(points){
 const daily=new Map();
 for(const point of points){
  const day=priceDay(point[0]);
  daily.set(day,[day,...point.slice(1)]);
 }
 return [...daily.values()];
}
function chartFrame(points,start,end,w,h){
 const values=points.map(p=>p[2]),low=Math.min(...values),high=Math.max(...values);
 return {low,high,x:p=>2+(p[0]-start)/Math.max(1,end-start)*(w-4),
  y:v=>high===low?h/2:2+(high-v)/(high-low)*(h-4)};
}
function storefrontEligible(kind){
 return !state.stores.size||state.stores.has(kind==='external'?'other':kind);
}
function visiblePriceDays(){
 if(!storefrontEligible('steam'))return storefrontEligible('xbox')?xboxDays:[];
 return storefrontEligible('xbox')?allPriceDays:steamDays;
}
function xboxStoreUrl(record){
 return typeof record?.store_id==='string'&&/^[A-Z0-9]{12}$/.test(record.store_id)?
  'https://www.xbox.com/fr-FR/games/store/-/'+record.store_id:'';
}
function priceOffers(g,eligible=storefrontEligible){
 const result=[],xbox=xboxRecordForEntry(g.raw),steam=g.raw.steam_member;
 if(steam&&eligible('steam')){
  const offer=g.offers.find(o=>o.kind==='steam')||{entry:g,kind:'steam',label:storeLabels.steam,url:''};
  const history=historyForEntry(g.raw)||[],latest=history.at(-1),known=g.free===true||(g.raw.currency==='EUR'&&g.price!==null);
  const amount=latest?.[2]??(known?Math.round(g.price*100):null);
  const original=latest?.[1]??(g.original!==null?Math.round(g.original*100):null);
  result.push({...offer,amount,original,discount:latest?.[3]??g.discount,free:latest?.[4]??g.free,history});
 }
 if(xbox&&eligible('xbox')){
  const offer=g.offers.find(o=>o.kind==='xbox')||{entry:g,kind:'xbox',label:storeLabels.xbox,url:''};
  const latest=xbox.history.at(-1);
  result.push({...offer,url:xboxStoreUrl(xbox)||offer.url,amount:latest?.[2]??null,original:latest?.[1]??null,discount:latest?.[3]??null,
   free:false,history:xbox.history,gamePass:xbox.game_pass===true,verifiedAt:xbox.verified_at});
 }
 // Preserve a known legacy non-Steam purchase only for its source storefront.
 const source=g.offers[0];
 if(!steam&&source&&source.kind!=='xbox'&&eligible(source.kind)&&(g.free===true||g.raw.currency==='EUR'&&g.price!==null))
  result.push({...source,amount:Math.round(g.price*100),original:g.original!==null?Math.round(g.original*100):null,discount:g.discount,free:g.free,history:[]});
 return result;
}
function comparePrice(a,b){
 return (a.amount??Infinity)-(b.amount??Infinity)||Number(b.kind==='steam')-Number(a.kind==='steam')||a.entry.id-b.entry.id;
}
function bestPrice(members,eligible=storefrontEligible){
 return members.flatMap(g=>priceOffers(g,eligible)).filter(o=>o.amount!==null).sort(comparePrice)[0]||null;
}
function latestPriceChange(members){
 const times=members.flatMap(g=>priceOffers(g)).map(o=>o.history.length>1?o.history.at(-1)[0]:0);
 return Math.max(0,...times)||null;
}
function historySeries(members){
 const stores=new Map();
 for(const offer of members.flatMap(g=>priceOffers(g)).filter(o=>o.history.length).sort(comparePrice)){
  if(!stores.has(offer.kind))stores.set(offer.kind,offer);
 }
 return [...stores.values()].sort((a,b)=>Number(b.kind==='steam')-Number(a.kind==='steam'));
}
function plotLine(points,frame,start,displayEnd,detail,kind,days,backfillStart=null,single=false){
 // Extend the sole observed price for display only. Markers stay on actual dates.
 const line=single?[[start,...points[0].slice(1)],[displayEnd,...points[0].slice(1)]]:
  backfillStart===null?[]:[[backfillStart,...points[0].slice(1)]];
 if(!single){
  const dates=[...new Set([...days,...points.map(p=>p[0])])].sort((a,b)=>a-b);
  let observed=0;
  for(const day of dates){
   if(day<Math.max(start,points[0][0]))continue;
   if(day>displayEnd)break;
   while(observed+1<points.length&&points[observed+1][0]<=day)observed++;
   const quote=points[observed];
   line.push(day===quote[0]?quote:[day,...quote.slice(1)]);
  }
 }
 // Both series use the same price-dependent interpolation on the same frame.
 const steps=16;
 const span=Math.max(1,frame.high-frame.low);
 const band=p=>Math.max(0,Math.min(steps,(frame.high-p)/span*steps));
 const color=(i,property)=>' style="--history-blue:'+100*i/steps+'%;'+property+':var(--history-color)"';
 const paths=Array.from({length:steps+1},()=>[]);
 for(let i=1;i<line.length;i++){
  const a=line[i-1],b=line[i];
  const ax=frame.x(a),ay=frame.y(a[2]),bx=frame.x(b),by=frame.y(b[2]);
  const start=Math.round(band(a[2])),end=Math.round(band(b[2]));
  const direction=Math.sign(end-start);
  let t=0;
  for(let j=start;;j+=direction){
   const last=j===end;
   const value=frame.high-(j+direction/2)/steps*span;
   const next=last?1:(value-a[2])/(b[2]-a[2]);
   const coord=u=>(ax+(bx-ax)*u).toFixed(2)+' '+(ay+(by-ay)*u).toFixed(2);
   paths[j].push('M'+coord(t)+' L'+coord(next));
   if(last)break;
   t=next;
  }
 }
 const strokes=paths.map((path,i)=>path.length?'<path class="history-line"'+color(i,'stroke')+' d="'+path.join(' ')+'"/>':'').join('');
 const markers=(detail?points:points.slice(-1)).filter(p=>p[0]>=start&&p[0]<=displayEnd).map((p,i,arr)=>{
  const x=frame.x(p).toFixed(2),y=frame.y(p[2]).toFixed(2),latest=i===arr.length-1,shade=Math.round(band(p[2]));
  if(!detail)return '<circle cx="'+x+'" cy="'+y+'" r="1.75"'+color(shade,'fill')+' class="history-point"/>';
  // Use round, non-scaling stroke caps so a stretched chart cannot stretch a point.
  const path=' d="M'+x+' '+y+'h0"';
  return '<g class="history-dot'+(latest?' history-dot-latest':'')+'"><path class="history-dot-outline"'+path+
   '/><path class="history-point"'+color(shade,'stroke')+path+'/></g>';
 }).join('');
 const seriesOpen='<g class="history-series history-'+kind+'">';
 return [seriesOpen+strokes+'</g>',seriesOpen+markers+'</g>'];
}
function xboxBackfillStart(series,start){
 const steam=series.find(o=>o.kind==='steam');
 const xbox=series.find(o=>o.kind==='xbox');
 if(!steam||!xbox)return null;
 const beginning=Math.max(start,steam.points[0][0]);
 return beginning<xbox.points[0][0]?beginning:null;
}
function plotHistory(series,frame,w,h,start,displayEnd,detail,days){
 const xboxStart=xboxBackfillStart(series,start);
 // Blend only the traces. Markers stay outside the isolated group.
 const traces=[], markers=[];
 for(const {points,kind,history} of series){
  const [trace,marker]=plotLine(points,frame,start,displayEnd,detail,kind,days,kind==='xbox'?xboxStart:null,history.length===1);
  traces.push(trace);
  markers.push(marker);
 }
 return '<svg class="history-plot" viewBox="0 0 '+w+' '+h+'" preserveAspectRatio="none" aria-hidden="true"><g class="history-traces">'+traces.join('')+'</g>'+markers.join('')+'</svg>';
}
function rowHistory(members){
 const days=visiblePriceDays(),end=days.at(-1)??0;
 const start=days.length>1?Math.max(end-30*86400,days[0]):end-30*86400;
 const series=historySeries(members).map(o=>({...o,points:dailyQuotes(o.history).filter(p=>
  p[0]<=end&&(p[0]>=start||o.history.length===1))})).filter(o=>o.points.length);
 const xboxStart=xboxBackfillStart(series,start);
 if(xboxStart===null&&!series.some(o=>o.points.length>1||o.history.length===1))return noPriceHistory;
 const label=series.map(({kind,points,history})=>storeLabels[kind]+' France price history, '+
  points.filter(p=>p[0]>=start).length+' days with recorded prices in this period; latest '+quoteLabel(points.at(-1))+'.'+
  (history.length===1?' The only recorded price is extended across the chart for display.':'')).join(' ')+
  (xboxStart===null||series.find(o=>o.kind==='xbox')?.history.length===1?'':' The first Xbox price is carried back to the first visible Steam observation for display only.')+
  ' Open game details for dates and amounts.';
 const frame=chartFrame(series.flatMap(o=>o.points),start,end,156,22);
 return '<span class="prices-spark" role="img" aria-label="'+esc(label)+'">'+plotHistory(series,frame,156,22,start,end,false,days)+'</span>';
}
function historyLegend(kinds){
 return '<span class="history-legend">'+kinds.map(k=>'<span><i class="history-swatch history-'+k+'" aria-hidden="true"></i>'+esc(storeLabels[k])+'</span>').join('')+'</span>';
}
function gamePassBadge(members){
 return storefrontEligible('xbox')&&members.some(g=>xboxRecordForEntry(g.raw)?.game_pass===true)?
  '<span class="prices-pass" role="img" aria-label="Included in PC Game Pass" title="Included in PC Game Pass">'+storeSymbol('xbox')+'Pass</span>':'';
}
function priceStoreLabel(offer){
 const label=esc(offer.label),link=safeUrl(offer.url);
 return link?'<a class="prices-store-name" href="'+esc(link)+'" target="_blank" rel="noopener noreferrer">'+label+'</a>':'<span class="prices-store-name">'+label+'</span>';
}
function priceStorefronts(members,winner,highlightSource=false){
 const stores=new Map();
 function add(offer,prefer=false){
  if(!storefrontEligible(offer.kind)||offer.label==='Store unknown')return;
  const key=offer.kind==='external'?offer.label:offer.kind;
  const current=stores.get(key);
  if(!current||offer.url&&(prefer||!current.url))stores.set(key,offer);
 }
 for(const member of members){
  member.offers.forEach(offer=>add(offer));
  priceOffers(member).forEach(offer=>add(offer,true));
 }
 if(winner){
  const key=winner.kind==='external'?winner.label:winner.kind;
  const current=stores.get(key);
  stores.set(key,{...winner,url:winner.url||(current?.entry.id===winner.entry.id?current.url:''),priceSource:highlightSource});
 }
 const icons=[...stores.values()].sort((a,b)=>Number(b.kind==='steam')-Number(a.kind==='steam')||a.label.localeCompare(b.label)).map(offerIcon).join('');
 const badge=gamePassBadge(members);
 return icons||badge?'<span class="prices-offer-store" role="group" aria-label="Storefronts">'+icons+badge+'</span>':'';
}
function pricesTable(items){
 const kinds=[...(steamDays.length&&storefrontEligible('steam')?['steam']:[]),...(xboxDays.length&&storefrontEligible('xbox')?['xbox']:[])];
 const note=kinds.includes('xbox')?'Prices · France (EUR) · Open a game for exact observations. '+historyLegend(kinds):
  'Prices · Open a game for exact observations.'+(kinds.includes('steam')?' History: Steam France (EUR).':'');
 return '<div class="prices-table"><p class="table-note">'+note+'</p><table aria-label="Catalogue prices"><colgroup><col class="prices-name-col"><col class="prices-store-col"><col class="prices-value-col"><col class="prices-promo-col"><col class="prices-history-col"></colgroup><thead><tr><th scope="col">Game<span class="prices-mobile"> / store</span></th><th scope="col" class="prices-store">Storefront</th><th scope="col" class="prices-number">Price</th><th scope="col" class="prices-promo prices-number">Discount</th><th scope="col">History</th></tr></thead><tbody>'+items.map(g=>{
  const members=groupMembers(g).filter(member=>matches(member)),offer=bestPrice(members);
  const discount=offer&&offer.discount>0?'<span class="discount">−'+esc(offer.discount)+'%</span>':'';
  const unavailable='<span class="price-missing" role="img" aria-label="Current price unavailable">—</span>';
  const amount=offer?'<span class="price-now">'+esc(offer.free?'FREE':historyMoney.format(offer.amount/100))+'</span>':unavailable;
  const store=priceStorefronts(members,offer,true)||'<span class="price-missing">—</span>';
  return '<tr><td>'+name(g,pricesGameName(g))+'<div class="prices-mobile prices-store-mobile">'+store+'</div></td><td class="prices-store">'+store+'</td><td class="prices-number'+(offer?'':' prices-unavailable')+'">'+amount+(discount?'<div class="prices-mobile prices-promo-mobile">'+discount+'</div>':'')+'</td><td class="prices-promo prices-number">'+(discount||'<span class="price-missing" aria-hidden="true">—</span>')+'</td><td>'+rowHistory(members)+'</td></tr>';
 }).join('')+'</tbody></table></div>';
}
function storePriceHistory(members){
 const series=historySeries(members).map(o=>({...o,points:dailyQuotes(o.history)}));
 if(!series.length)return '';
 const {kind}=series[0],sourceLabel=series.length>1?'France · EUR':storeLabels[kind]+' France · EUR';
 const timeline=series.flatMap(o=>o.history.map(p=>({p,kind:o.kind}))).sort((a,b)=>b.p[0]-a.p[0]||a.kind.localeCompare(b.kind)).map(({p,kind})=>{
  const qualifier=p[4]?'Free to play':p[1]>0&&p[2]===0?'€0 offer; terms may vary':p[3]?`${p[3]}% off · base ${historyMoney.format(p[1]/100)}`:'';
  return `<li><time datetime="${new Date(p[0]*1000).toISOString()}">${esc(historyDate.format(new Date(p[0]*1000)))}</time> · ${esc(storeLabels[kind])} · ${esc(quoteLabel(p))}${qualifier?' · '+esc(qualifier):''}</li>`;
 }).join('');
 const points=series.flatMap(o=>o.points),days=visiblePriceDays();
 const firstObserved=Math.min(...points.map(p=>p[0])),lastObserved=Math.max(...points.map(p=>p[0]));
 const end=Math.max(lastObserved,days.at(-1)??0),w=400,h=82;
 const single=series.some(o=>o.history.length===1);
 const periodStart=days.length>1?Math.max(end-30*86400,days[0]):end-30*86400;
 const start=single&&firstObserved===lastObserved?Math.min(periodStart,firstObserved):firstObserved;
 const frame=chartFrame(points,start,end,w,h);
 const formatDate=p=>chartDate.format(new Date(p*1000));
 const labels=frame.high===frame.low?[frame.high]:[frame.high,(frame.high+frame.low)/2,frame.low];
 const aria=series.map(o=>storeLabels[o.kind]+' latest '+quoteLabel(o.history.at(-1))).join('; ')+'. Expand Price timeline for exact dates and amounts.';
 const chart=end===start?'<p class="history-single muted">Only one day of price observations.</p>':
  '<div class="history-chart" role="img" aria-label="'+esc(aria)+'"><div class="history-values" aria-hidden="true">'+labels.map(v=>'<span>'+esc(historyMoney.format(v/100))+'</span>').join('')+'</div><div class="history-chart-main">'+plotHistory(series,frame,w,h,start,end,true,days)+'<div class="history-dates" aria-hidden="true"><span>'+esc(formatDate(start))+'</span><span>'+esc(formatDate(end))+'</span></div></div></div>';
 return '<section class="price-history-card" aria-label="Price history"><span class="history-source">'+esc(sourceLabel)+'</span>'+
  (series.length>1?historyLegend(series.map(o=>o.kind)):'')+chart+'<details class="price-timeline"><summary>Price timeline</summary><ol>'+timeline+'</ol><p class="detail-note">The chart connects catalogue dates, using the last known price when no new value was recorded. '+(single?'If only one price was recorded for a storefront, that price is extended across the chart for display only. ':'')+(xboxBackfillStart(series,start)===null||series.find(o=>o.kind==='xbox')?.history.length===1?'':'The first Xbox price is carried back to the first Steam observation for display only. ')+'The timeline lists recorded observations only. Check the storefront for the live offer.</p></details></section>';
}
function pricesDetail(members){
 const offer=bestPrice(members);
 const source=offer?priceStoreLabel(offer):'';
 const storefronts=priceStorefronts(members,offer);
 const amount=offer?esc(offer.free?'FREE':historyMoney.format(offer.amount/100)):'<span class="muted">Price unavailable</span>';
 const discounted=offer?.discount>0;
 const discount=discounted?'<span class="discount">−'+esc(offer.discount)+'%</span>':'';
 const original=discounted&&offer.original!==null?'<s class="price-original">'+esc(historyMoney.format(offer.original/100))+'</s>':'';
 const verified=offer?.verifiedAt?'<small class="offer-source">Last verified '+esc(historyDate.format(new Date(offer.verifiedAt*1000)))+'</small>':'';
 return '<div class="price-row"><span class="price-now">'+amount+'</span>'+original+discount+source+storefronts+'</div>'+verified;
}
function renderDetail(g){
 $('detailTitle').textContent=state.mode==='prices'?pricesGameName(g):g.name;
 const r=g.raw,u=safeUrl(value(g,'cover_image'));
 const fact=(label,value)=>`<div class="fact"><small>${esc(label)}</small><span>${esc(value===''||value===null?'—':value)}</span></div>`;
 const section=(label,html)=>`<section class="detail-section"><h3>${esc(label)}</h3>${html}</section>`;
 const pillList=k=>`<div class="pills">${listPills(g,k,Infinity,true)}</div>`;
 const coverApp=u?new URL(u).pathname.match(/\/steam\/apps\/(\d+)\//)?.[1]:null;
 const playtestApp=r.store_url.match(/^https:\/\/store\.steampowered\.com\/app\/(\d+)\/?$/)?.[1];
 const parentCover=g.type==='beta'&&coverApp&&playtestApp&&coverApp!==playtestApp;
 const coverLabel=parentCover?'Base game cover':g.name+' cover';
 const coverHtml=u?`<div class="detail-art"><span class="detail-cover-fallback">Cover unavailable</span><img class="detail-cover" src="${esc(u)}" alt="${esc(coverLabel)}" decoding="async"></div>`:'<div class="detail-art"><span class="detail-cover-fallback">Cover unavailable</span></div>';
 const short=value(g,'short_description')?`<p class="detail-description detail-intro">${esc(value(g,'short_description'))}</p>`:'';
 const members=groupMembers(g).filter(member=>state.mode==='prices'?matches(member):storeMatches(member));
 const priceHistory=storePriceHistory(members);
 const related=state.mode==='prices'?members:groupMembers(g);
 const summary=fact('Release',release(g))+fact('Steam-sourced Metacritic',g.rating===null?'—':g.rating+'/100')+fact('Age rating',g.age)+fact('Warning score',warningScoreDetail(g))+fact('Steam recommendations',g.recommendations)+fact('DLC count',g.dlc)+fact('Coming soon',g.soon===null?'Unknown':g.soon?'Yes':'No')+fact('Developer',value(g,'developer'))+fact('Publisher',value(g,'publisher'))+fact('Free game',g.free===null?'Unknown':g.free?'Yes':'No')+fact('Currency',r.currency);
  $('detailBody').innerHTML=`<div class="detail-hero${priceHistory?' has-price-history':''}"><div class="detail-primary">${coverHtml}<div class="detail-intro-block">${parentCover?'<p class="muted offer-source">Base game cover</p>':''}<div class="heading detail-price">${state.mode==='prices'?pricesDetail(members):price(g,true)+storeLink(g)}</div>${siblings(g).length?'<p class="muted offer-source">Details for '+esc(entryStoreLabel(g))+'</p>':''}${status(g,true)}${short}</div></div>${priceHistory}<div class="detail-summary"><div class="facts">${summary}</div>${section('Capabilities',flags(g,true))}</div></div><div class="detail-secondary">${section('Boosteroid genres',pillList('genres'))}${section(groups.steamGenres,pillList('steamGenres'))}${section('Steam tags',pillList('tags'))}${section('Steam categories',`<div class="pills">${g.categories.length?g.categories.map(v=>`<span class="pill">${esc(v)}</span>`).join(''):'—'}</div>`)}${section('Content warnings',warn(g,true))}</div>${related.length>1?section('Other storefront entries',relatedEntries(g,related)):''}${section('Description',`<p class="detail-description">${value(g,'long_description')?descriptionRuns(value(g,'long_description'),true):esc(value(g,'short_description')||'—')}</p>`)}${sharedNote(g)?`<p class="detail-note">${esc(sharedNote(g))}</p>`:''}<p class="detail-note">Curated snapshot; shared metadata is sourced from the same game group. Missing values without a source remain unknown. Warning categories are derived from supplied wording, not official ratings. Offer availability is not a live service or checkout guarantee.</p>`;
}
function showDetail(id){const g=dataById.get(Number(id));if(!g)return;if(!$('detail').open){lastFocus=document.activeElement;currentDetail=g;renderDetail(g);$('detail').showModal();$('detail').scrollTop=0;}else if(currentDetail?.id!==g.id){currentDetail=g;renderDetail(g);$('detail').scrollTop=0;$('detailTitle').setAttribute('tabindex','-1');$('detailTitle').focus({preventScroll:true});} }
function openDrawer(open){if(open)setStoreDropdown(false);const mobile=matchMedia('(max-width:900px)').matches;if(mobile){$('layout').classList.toggle('drawer-open',open);$('shade').hidden=!open;$('filterToggle').setAttribute('aria-expanded',String(open));document.body.style.overflow=open?'hidden':'';if(open)$('closeDrawer').focus();else $('filterToggle').focus()}else{state.desktopOpen=open;$('layout').classList.toggle('closed',!open);$('filterToggle').setAttribute('aria-expanded',String(open))}if(open)refreshFacets()}
let toastTimer;function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,1700)}
function debounce(fn,delay){let timer;return (...args)=>{clearTimeout(timer);timer=setTimeout(()=>fn(...args),delay)}}
$('catalogueNotice').textContent=(isPreview?'UX PROTOTYPE · ':'CURATED SNAPSHOT · ')+games.length.toLocaleString('en-US')+' games · '+data.length.toLocaleString('en-US')+' entries';if(!isPreview){for(const option of $('pageSize').querySelectorAll('option'))if([4,6].includes(Number(option.value)))option.remove();if([4,6].includes(state.size)){state.size=demoSizes[state.mode];manualSize=false;}}$('brandIcon').innerHTML=icon('gamepad');$('searchIcon').innerHTML=icon('search');$('filterToggle').innerHTML=icon('filter')+'<span class="filter-label">Filters</span>';$('views').innerHTML=modes.map(([k,label,ico])=>`<button data-mode="${k}" aria-label="${label}" data-tip="${label}" aria-pressed="${state.mode===k}">${icon(ico)}<span class="viewlabel">${label}</span></button>`).join('');
initRanges();
$('ranges').addEventListener('input',e=>{if(e.target.matches('[data-range]'))changeRange(e.target)});
$('ranges').addEventListener('change',e=>{if(e.target.matches('[data-range]'))changeRange(e.target)});
$('facets').addEventListener('input',e=>{const k=e.target.dataset.facetSearch;if(k){facetQuery[k]=e.target.value;refreshFacets()}});
$('search').addEventListener('input',debounce(e=>{state.query=e.target.value;state.page=1;schedule()},140));$('storeToggle').addEventListener('click',()=>setStoreDropdown($('storeOptions').hidden));
$('storeChoices').addEventListener('change',e=>{const key=e.target.dataset.storeChoice;if(key&&setStoreSelected(key,e.target.checked))schedule()});
$('clearStores').addEventListener('click',()=>{state.stores.clear();state.page=1;schedule()});
document.addEventListener('click',e=>{if(!$('storeOptions').hidden&&!e.composedPath().includes($('storeDropdown')))setStoreDropdown(false)});
document.addEventListener('focusin',e=>{if(!$('storeOptions').hidden&&!$('storeDropdown').contains(e.target))setStoreDropdown(false)});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('storeOptions').hidden){e.preventDefault();setStoreDropdown(false,true)}});
$('sort').addEventListener('change',e=>setSort(e.target.value));$('direction').addEventListener('click',()=>{if(state.sort==='id')return;state.dir*=-1;state.page=1;schedule()});$('pageSize').addEventListener('change',e=>{manualSize=true;state.size=Number(e.target.value);state.page=1;schedule()});$('clear').addEventListener('click',reset);$('filterToggle').addEventListener('click',()=>openDrawer(matchMedia('(max-width:900px)').matches?!$('layout').classList.contains('drawer-open'):!state.desktopOpen));$('shade').addEventListener('click',()=>openDrawer(false));$('closeDrawer').addEventListener('click',()=>openDrawer(false));$('applyDrawer').addEventListener('click',()=>openDrawer(false));
$('help').addEventListener('click',()=>{$('guideBody').innerHTML=Object.entries(fields).map(([k,[label,ico]])=>`<p style="margin-bottom:10px">${icon(ico)} &nbsp; ${label}</p>`).join('')+'<div class="warning-guide" aria-label="Warning badge meanings">'+warningOrder.map(label=>'<span class="pill '+warningClass(label)+'">'+warningSymbol(label)+' · '+esc(label)+' · '+warningImportance[label]+'/30</span>').join('')+'</div><p class="muted">Warning hue identifies the semantic family; all warning categories have unique priorities from 0 to 30. Intensity increases in visible steps every three points, with smaller increments between steps. Steam-specific badges retain distinct icons and stronger chroma. PEGI and explicit required-age pills use the same intensity bands, based on the stated age normalized from 0–20 to 0–30, not the combined warning score. Importance 30 to 0 is the viewer’s display priority (0 and 1 mean details and filters only), not an official rating or an objective severity assessment. Regular cards show up to nine abbreviated or symbolic warnings; compact cards show four; both tables show up to ten. Compact cards omit capability icons, which remain available in the other views, details and filters. ' +(xboxMetadata?'The existing warning score counts distinct detected warnings, including those outside the preview, plus six times one valid age rating. Overlapping Microsoft and existing evidence is counted once; distinct findings such as blood or gore stay separate. Verified Steam and Xbox entries for the same catalogue game can share new evidence. Existing valid age takes precedence over Microsoft PEGI.':'Warning score combines distinct detected warning priorities, including those outside the preview, plus six times the source PEGI or explicit required age. Steam descriptor IDs 1–5 have distinct icons and set a minimum for overlapping text warning points, without charging for the same theme twice.')+ ' Unknown IDs remain uninterpreted. Missing components add no points and remain unknown; scores with neither component sort last. This is a sorting heuristic, not a safety or official age rating. Open details for all descriptors. Missing values are omitted from cards and tables; blank does not mean unrestricted or unsupported. One game is shown per matched group. Store symbols open the actual store, or entry details when no link exists. Prices and other offer fields describe the selected matching entry; open details to compare stores. The header Stores selector combines selected storefronts with OR; no selection shows all. Selected content warnings use AND (all must match); other facets use OR within the same dimension. Game metadata fills missing values from grouped Steam entries regardless of selected stores. Store and offer filters must match one entry; counts represent distinct games.</p><p class="muted">New first orders games by descending Boosteroid ID, an approximation of catalogue addition order, not a confirmed addition date. Re-enabled older entries may retain their original ID.</p><p class="muted">Language and discrimination remain in filters and details but are omitted from listing badges. Offer icon: check = offer available; cross = no offer/delisted/unlisted; clock = coming soon; package or lock = special acquisition conditions. Green = supported or full controller support. Blue P = partial controller support. Grey = not supported. Amber with ? = unknown in details. Click any visible state to toggle its filter. Tags and badges also toggle filters; active filters can be removed at the top. On touch devices, use this guide for icon meanings. Use Tab and Enter to operate controls with a keyboard.</p>';$('guide').showModal()});
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b||b.disabled)return;const d=b.dataset;if(d.facetToggle){const k=d.facetToggle;facetOpen.has(k)?facetOpen.delete(k):facetOpen.add(k);refreshFacets();return}if(d.facetMore){const k=d.facetMore;facetMore.has(k)?facetMore.delete(k):facetMore.add(k);refreshFacets();return}if(d.removeStore){setStoreSelected(d.removeStore,false);schedule();return}if(d.removeRange){delete state.ranges[d.removeRange];syncRanges(d.removeRange);state.page=1;schedule();return}if(d.preview){togglePreview(b);return}if(d.filter){toggleFilter(d.filter,d.value);return}if(d.game){showDetail(d.game);return}if(d.mode){if(changeViewMode(d.mode,visibleViewAnchor()))schedule();return}if(d.sort){setSort(d.sort);return}if(d.page){state.page=Number(d.page);schedule();$('paginationTop').scrollIntoView({block:'start'});return}if('reset'in d){reset();return}if(d.close)$(d.close).close()});
for(const dialog of [$('detail'),$('guide')]){dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});} $('detail').addEventListener('close',()=>{const id=currentDetail?.id;currentDetail=null;if(lastFocus?.isConnected)lastFocus.focus({preventScroll:true});else{const next=[...$('results').querySelectorAll('button[data-game]')].find(el=>Number(el.dataset.game)===id)||$('search');next.focus({preventScroll:true});}});
document.addEventListener('error',e=>{if(e.target instanceof HTMLImageElement)e.target.hidden=true},true);
const tooltip=$('tooltip');let tipTarget=null;function showTip(el){if(!el?.dataset.tip||matchMedia('(hover:none)').matches)return;tipTarget=el;tooltip.textContent=el.dataset.tip;tooltip.classList.add('show');let r=el.getBoundingClientRect();tooltip.style.left=Math.max(6,Math.min(innerWidth-tooltip.offsetWidth-6,r.left+(r.width-tooltip.offsetWidth)/2))+'px';tooltip.style.top=(r.top>tooltip.offsetHeight+8?r.top-tooltip.offsetHeight-7:r.bottom+7)+'px'}function hideTip(){tipTarget=null;tooltip.classList.remove('show')}
document.addEventListener('pointerover',e=>{const el=e.target.closest('[data-tip]');if(el&&el!==tipTarget)showTip(el)});document.addEventListener('pointerout',e=>{if(tipTarget&&!tipTarget.contains(e.relatedTarget))hideTip()});document.addEventListener('focusin',e=>showTip(e.target.closest('[data-tip]')));document.addEventListener('focusout',hideTip);document.addEventListener('scroll',hideTip,true);document.addEventListener('click',hideTip);document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('layout').classList.contains('drawer-open'))openDrawer(false);if(e.key==='Tab'&&$('layout').classList.contains('drawer-open')&&!$('detail').open){const focusables=[...$('sidebar').querySelectorAll('button:not(:disabled),select,input')].filter(x=>x.getClientRects().length);if(e.shiftKey&&document.activeElement===focusables[0]){e.preventDefault();focusables.at(-1).focus()}else if(!e.shiftKey&&document.activeElement===focusables.at(-1)){e.preventDefault();focusables[0].focus()}}});

let previewTarget=null,previewPinned=false;
function hidePreview(){if(previewTarget)previewTarget.setAttribute('aria-expanded','false');previewTarget=null;previewPinned=false;$('coverPreview').hidden=true;}
function showPreview(b,pinned=false){const g=dataById.get(Number(b.dataset.preview));const u=g&&safeUrl(value(g,'cover_image'));if(!u)return;if(previewTarget&&previewTarget!==b)hidePreview();previewTarget=b;previewPinned=pinned;b.setAttribute('aria-expanded','true');const el=$('coverPreview');el.innerHTML='<img src="'+esc(u)+'" alt=""><p>'+esc(g.name)+'</p>';el.hidden=false;const r=b.getBoundingClientRect();el.style.left=Math.max(6,Math.min(innerWidth-el.offsetWidth-6,r.left))+'px';el.style.top=Math.max(6,Math.min(innerHeight-el.offsetHeight-6,r.bottom+6))+'px';}
function togglePreview(b){if(previewTarget===b&&previewPinned)hidePreview();else showPreview(b,true);}
document.addEventListener('pointerover',e=>{const b=e.target.closest('[data-preview]');if(b&&e.pointerType!=='touch'&&!previewPinned)showPreview(b)});
document.addEventListener('pointerout',e=>{if(previewTarget&&!previewPinned&&!previewTarget.contains(e.relatedTarget))hidePreview()});
document.addEventListener('focusin',e=>{const b=e.target.closest('[data-preview]');if(b&&matchMedia('(hover:hover)').matches&&!previewPinned)showPreview(b)});
document.addEventListener('focusout',e=>{if(previewTarget&&!previewPinned&&e.target===previewTarget)hidePreview()});
document.addEventListener('click',e=>{if(previewTarget&&!e.target.closest('[data-preview]'))hidePreview()});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&previewTarget)hidePreview()});
document.addEventListener('scroll',hidePreview,true);
matchMedia('(max-width:900px)').addEventListener('change',()=>{$('layout').classList.remove('drawer-open');$('shade').hidden=true;document.body.style.overflow='';$('filterToggle').setAttribute('aria-expanded',String(!matchMedia('(max-width:900px)').matches&&state.desktopOpen));if(filtersVisible())refreshFacets()});if(matchMedia('(max-width:900px)').matches)$('filterToggle').setAttribute('aria-expanded','false');render();

