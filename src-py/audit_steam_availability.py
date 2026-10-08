import argparse,csv,json,re,html,time,urllib.request
from pathlib import Path
from datetime import datetime,timezone

def main():
    parser=argparse.ArgumentParser(description='Audit Steam store pages for paid games without prices. Saves HTML and results.json; does not generate the curated audit CSV.')
    project=Path(__file__).resolve().parents[1]
    parser.add_argument('-i','--input',type=Path,default=project/'data/output/boosteroid-only_steam_curated.csv')
    parser.add_argument('-o','--output',type=Path,default=project/'data/audits/steam-availability')
    args=parser.parse_args()
    root=args.output;root.mkdir(parents=True,exist_ok=True)
    rows=list(csv.DictReader(open(args.input,encoding='utf-8-sig'),delimiter=';'))
    rows=[r for r in rows if not r['price_current'].strip() and r['is_free']=='false' and r['api_status']=='ok']
    results=[]
    def clean(s):
     s=re.sub(r'<(script|style)\b[^>]*>.*?</\1>',' ',s,flags=re.S|re.I)
     return re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>',' ',s))).strip()
    for r in rows:
     url=f"https://store.steampowered.com/app/{r['steam_appid']}/?cc=fr&l=english"
     item={'title':r['title'],'appid':r['steam_appid'],'url':url,'checked_at':datetime.now(timezone.utc).isoformat()}
     try:
      req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Cookie':'birthtime=568022401; lastagecheckage=1-January-1988; wants_mature_content=1'})
      with urllib.request.urlopen(req,timeout=35) as response:
       raw=response.read().decode('utf-8'); item['final_url']=response.url
      (root/(r['steam_appid']+'.html')).write_text(raw,encoding='utf-8')
      text=clean(raw)
      notices=[clean(m) for m in re.findall(r'<div[^>]*class="[^"]*notice_box_content[^\"]*"[^>]*>(.*?)</div>',raw,re.S)]
      # Store purchase region, excluding later DLC/recommendation sections.
      start=raw.find('id="game_area_purchase"')
      end=raw.find('id="game_area_description"',start)
      area=clean(raw[start:end if end>start else start+28000]) if start>=0 else ''
      item.update(notices=notices,purchase_text=area[:6500],page_title=clean(re.search(r'<title>(.*?)</title>',raw,re.S).group(1)))
      item['signals']={key:bool(re.search(pat,area,re.I)) for key,pat in {'cart':'Add to Cart','free':'Play Game|Free To Play|Free to Play|Download','request_access':'Request Access','coming_soon':'Coming soon|not yet available|Planned Release','delisted':'no longer available|unavailable in your region|not available for purchase'}.items()}
     except Exception as e:item['error']=str(e)
     results.append(item)
     (root/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
     print(json.dumps(item,ensure_ascii=False),flush=True)
     time.sleep(1.2)
    

if __name__ == '__main__':
    main()
