// Exercise the actual Prices and detail renderers with bundled Steam/Xbox entries.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../src-py/html-template/viewer.js'),'utf8');
const fields=['boosteroid_id','title','steam_member','game_group_id','release_date','metacritic_score','price_current','price_original','discount_percent','recommendations_count','dlc_count','content_type','boosteroid_collection','boosteroid_genres','steam_genres','steam_tags','steam_categories','content_warnings','age_rating','availability','is_free','coming_soon','controller_support','single_player','multiplayer','coop','pvp','local_multiplayer','online_multiplayer','split_screen','developer','publisher','short_description','long_description','store_url','cover_image','currency'];
function fixtureRow(id,title,group,steam,url,price,discount=null){
 const row=Object.fromEntries(fields.map(k=>[k,'']));
 Object.assign(row,{boosteroid_id:String(id),title,game_group_id:group,steam_member:steam,store_url:url,price_current:price??'',discount_percent:discount??'',currency:price!==null?'EUR':'',boosteroid_genres:'Action',is_free:price!==null?'false':'',boosteroid_collection:'Catalogue'});
 return fields.map(k=>row[k]);
}
const data={version:2,preview:false,fields,rows:[
 fixtureRow(1,'Resident Evil 3 (Steam)','alpha',true,'https://store.steampowered.com/app/10/','9.99',50),
 fixtureRow(2,'Resident Evil 3 (Xbox)','alpha',false,'https://www.xbox.com/en-US/games/store/old/9NCT87FKQ4GM',null),
 fixtureRow(3,'Geometry Dash (Steam)','',true,'https://store.steampowered.com/app/11/','8.99'),
 fixtureRow(4,'Core Keeper (Xbox)','',false,'',null),
 fixtureRow(5,'Subnautica 2 (Xbox)','',false,'',null),
 fixtureRow(6,'Psychonauts (Xbox)','',false,'',null),
]};
const day0=1765756800,day1=day0+86400;
const steamHistory={
 '10':[[day0,1999,1999,0,false],[day1,1999,999,50,false]],
 '11':[[day0,899,899,0,false],[day1,899,899,0,false]],
};
const xboxHistory={
 '2':{store_id:'9P7T44TTDL7M',game_pass:false,verified_at:day1,history:[[day1,2999,749,75,false]]},
 '4':{store_id:'9N7NQGF9BSTZ',game_pass:true,verified_at:day1,history:[[day0,1999,1999,0,false],[day1,1999,1199,40,false]]},
 '5':{store_id:'9PJPCB188SVG',game_pass:true,verified_at:null,history:[]},
 '6':{store_id:'9NCT87FKQ4GM',game_pass:null,verified_at:day1,history:[[day1,999,999,0,false]]},
};
const input={'catalogue-data':data,'steam-price-history':steamHistory,'xbox-price-history':xboxHistory};
function fixture(withXbox=true){
 const items=new Map(Object.entries(input).filter(([id])=>withXbox||id!=='xbox-price-history').map(([id,obj])=>[id,{textContent:JSON.stringify(obj)}]));
 items.set('detailTitle',{});items.set('detailBody',{});
 const ctx=vm.createContext({document:{getElementById:id=>items.get(id)},localStorage:{getItem:()=>null},URL,Intl,console});
 const prefix=source.split("$('catalogueNotice').textContent=")[0];
 vm.runInContext(prefix+`\nthis.x={state,data,filtered,pricesTable,table,card,show:g=>{renderDetail(g);return $('detailBody').innerHTML}};`,ctx);
 ctx.x.state.mode='prices';
 ctx.x.state.sort='price';
 ctx.x.state.dir=1;
 return ctx.x;
}
const row=(markup,id)=>markup.match(new RegExp('<tr><td><button class="name" data-game="'+id+'"[\\s\\S]*?</tr>'))?.[0]??'';
const v=fixture();
const html=()=>v.pricesTable(v.filtered());
assert.deepEqual(Array.from(v.filtered(),g=>g.id),[1,3,6,4,5]);
let markup=row(html(),1);
assert.match(markup,/€7\.49/);
assert.match(markup,/−75%/);
assert.doesNotMatch(markup,/−50%/);
assert.match(markup,/xbox\.com\/fr-FR\/games\/store\/-\/9P7T44TTDL7M/);
assert.match(markup,/history-steam/);
assert.match(markup,/history-xbox/);
assert.match(markup,/only recorded price is extended across the chart/);
const xboxStroke=markup.match(/class="history-series history-xbox">([\s\S]*?)<\/g>/)?.[1];
assert.match(xboxStroke,/d="M2\.00 [\d.]+ L154\.00 /);
assert.doesNotMatch(xboxStroke,/stroke-dasharray/);
assert.match(row(html(),5),/Included in PC Game Pass/);
assert.match(row(html(),5),/Current price unavailable/);
assert.doesNotMatch(row(html(),5),/€0|FREE|history-xbox/);
assert.match(row(html(),6),/€9\.99/);
assert.match(row(html(),6),/history-xbox/);
assert.match(v.show(v.filtered()[0]),/Steam · €9\.99/);
const twoStoreDetail=v.show(v.filtered()[0]);
assert.match(twoStoreDetail,/Xbox \/ Microsoft Store · €7\.49/);
assert.match(twoStoreDetail,/that price is extended across the chart for display only/);
assert.equal((twoStoreDetail.match(/<time [^>]+>[^<]+<\/time> · Xbox/g)||[]).length,1);
assert.match(v.show(v.filtered()[0]),/Last verified 16 Dec 2025/);
v.state.stores.add('steam');
assert.deepEqual(Array.from(v.filtered(),g=>g.id),[3,1]);
markup=row(html(),1);
assert.match(markup,/€9\.99/);
assert.match(markup,/−50%/);
assert.doesNotMatch(markup,/−75%/);
assert.match(markup,/history-steam/);
assert.match(markup,/history-xbox/);
const filteredDetail=v.show(v.filtered()[1]);
assert.match(filteredDetail,/history-xbox/);
assert.match(filteredDetail,/Xbox \/ Microsoft Store · €7\.49/);
v.state.stores.clear();v.state.stores.add('xbox');
markup=row(html(),2);
assert.match(markup,/<span class="price-now">€7\.49<\/span>/);
assert.doesNotMatch(markup,/−50%/);
assert.match(markup,/history-steam/);
assert.match(markup,/history-xbox/);
const xboxFilteredDetail=v.show(v.filtered()[0]);
assert.match(xboxFilteredDetail,/Steam · €9\.99/);
assert.match(xboxFilteredDetail,/store\.steampowered\.com\/app\/10/);
assert.equal((xboxFilteredDetail.match(/<time [^>]+>[^<]+<\/time> · Xbox/g)||[]).length,1);
for(const mode of ['cards','compact','table','dense']){
 v.state.mode=mode;
 const games=v.filtered();
 assert.deepEqual(Array.from(games,g=>g.id),[2,6,4,5]);
 const render=g=>mode==='table'||mode==='dense'?v.table([g],mode==='dense'):v.card(g);
 assert.match(render(games[0]),/€7\.49/);
 assert.match(render(games[0]),/−75%/);
 assert.doesNotMatch(render(games[3]),/€0|FREE/);
 const detail=v.show(games[0]).match(/class="heading detail-price">([\s\S]*?)<\/div><p/)[1];
 assert.match(detail,/€7\.49/);
 assert.match(detail,/−75%/);
 assert.doesNotMatch(detail,/€9\.99|−50%/);
 v.state.ranges.price={min:null,max:8};
 assert.deepEqual(Array.from(v.filtered(),g=>g.id),[2]);
 delete v.state.ranges.price;
}
const old=fixture(false);
assert.match(old.pricesTable(old.filtered()),/Steam France/);
assert.doesNotMatch(old.pricesTable(old.filtered()),/history-xbox|prices-pass/);
if(process.argv[2])fs.writeFileSync(process.argv[2],JSON.stringify(input));
console.log('Xbox Prices, winner provenance and discount, store filters, shared history, and Game Pass checks passed.');
