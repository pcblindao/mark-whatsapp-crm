from pathlib import Path
import json
import unicodedata
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
OUT=Path(__file__).resolve().parent
CHROME=Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe')
WIDTHS=(1440,1024,768,390)
if not CHROME.is_file(): raise SystemExit(f'Chrome not found: {CHROME}')
results=[]
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=str(CHROME),headless=True,args=['--no-sandbox'])
 for label,path,widths in [('pagina',ROOT/'index.html',WIDTHS),('entrar',ROOT/'entrar'/'index.html',(768,390))]:
  for width in widths:
   page=browser.new_page(viewport={'width':width,'height':1000},device_scale_factor=1)
   page.emulate_media(color_scheme='light',reduced_motion='reduce')
   page.goto(path.as_uri(),wait_until='domcontentloaded')
   lazy_cover_count=page.locator('.video-media img[loading=lazy]').count()
   page.evaluate('Array.from(document.images).forEach(i=>i.loading="eager")')
   try: page.wait_for_load_state('networkidle',timeout=10000)
   except Exception: pass
   page.wait_for_function("Array.from(document.images).filter(i=>i.src.startsWith('file:')).every(i=>i.complete&&(i.src.endsWith('.svg')||i.naturalWidth>0))",timeout=10000)
   metrics=page.evaluate('''() => {
    const chat=document.querySelector('#chat'), cb=chat?.getBoundingClientRect();
    const cards=[...document.querySelectorAll('.fl')].map(e=>{const r=e.getBoundingClientRect();return {name:e.innerText.replace(/\\s+/g,' ').trim(),overlapsChat:!!cb&&r.right>cb.left&&r.left<cb.right&&r.bottom>cb.top&&r.top<cb.bottom}});
    const overflow=[...document.querySelectorAll('body *')].filter(e=>!e.matches('.skip')&&!e.closest('.tabs')).filter(e=>{const r=e.getBoundingClientRect();return r.width&&(r.left < -1||r.right>innerWidth+1)}).map(e=>e.tagName.toLowerCase()+(e.className&&typeof e.className==='string'?'.'+e.className.trim().replace(/\\s+/g,'.'):'' )).slice(0,10);
    const cx=document.querySelector('.cx'),loginOverflow=cx&&cx.getBoundingClientRect().right>innerWidth+1;
    const support=document.querySelector('.support-float');
    const sr=support?.getBoundingClientRect();
    return {width:innerWidth,documentWidth:document.documentElement.scrollWidth,overflow,theme:getComputedStyle(document.documentElement).colorScheme,cards,chatPresent:!!chat,loginOverflow:!!loginOverflow,supportPresent:!!support,supportLabel:support?.getAttribute('aria-label'),supportHref:support?.href,supportWidth:sr?.width,supportHeight:sr?.height,mobileTrialVisible:!!document.querySelector('.mobile-trial')&&getComputedStyle(document.querySelector('.mobile-trial')).display!=='none',navLabels:[...document.querySelectorAll('#menu-principal a')].map(e=>e.textContent.trim())};
   }''')
   metrics['videoCoversLazy']=lazy_cover_count
   shot=OUT/f'{label}-{width}.png';page.screenshot(path=str(shot),full_page=True,animations='disabled')
   if label=='pagina' and width in (390,768):
    page.locator('.menu-toggle').click();metrics['menuOpened']=page.locator('.menu-toggle').get_attribute('aria-expanded')=='true';metrics['menuTrialVisible']=page.locator('#menu-principal a[href=\"/cadastro/\"]').is_visible();page.keyboard.press('Escape');metrics['menuEscapeClosed']=page.locator('.menu-toggle').get_attribute('aria-expanded')=='false'
   if label=='entrar': metrics['formFit']=not metrics['loginOverflow']
   if label=='pagina' and width==1440:
    page.locator('[data-counter="whatsapp"][data-change="1"]').click();page.locator('[data-counter="storage"][data-change="1"]').click();metrics['calculatorExample']=page.locator('#plan-total').inner_text().replace(chr(160),' ')
    metrics['videoIframesBeforeClick']=page.locator('.video-media iframe').count();page.locator('.video-card .play').first.click();metrics['videoEmbedAfterClick']='youtube-nocookie.com/embed/' in page.locator('.video-media iframe').get_attribute('src')
    metrics['videoIds']=page.locator('[data-video-id]').evaluate_all('(els)=>els.map(e=>e.dataset.videoId)')
    page.locator('[data-counter=\"whatsapp\"][data-change=\"1\"]').focus();page.keyboard.press('Enter');metrics['keyboardCount']=page.locator('#whatsapp-count').inner_text()
    metrics['keyboardTotal']=page.locator('#plan-total').inner_text().replace(chr(160),' ')
    metrics['liveTotal']=page.locator('#plan-total').get_attribute('aria-live')
    metrics['counterButtonSize']=page.locator('.counter button').first.evaluate('(e)=>{const r=e.getBoundingClientRect();return [r.width,r.height]}')
   results.append({'page':label,'screenshot':shot.name,**metrics});page.close()
 page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
 page.emulate_media(color_scheme='light',reduced_motion='reduce')
 page.goto((ROOT/'mockups'/'telas.html').as_uri(),wait_until='domcontentloaded')
 for name,file in [('inicio','inicio-metricas'),('atendimento','atendimento'),('marketing','marketing-detalhe')]:
  locator=page.locator(f'.screen[data-preview="{name}"]')
  locator.screenshot(path=str(OUT.parent/'assets'/'prints'/(file+'.png')))
  locator.screenshot(path=str(OUT/(f'mockup-{file}.png')))
 browser.close()
(OUT/'review.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
errors=[]
for row in results:
 issues=[]
 if row['documentWidth']>row['width'] or row['overflow'] or row['loginOverflow']:issues.append('overflow')
 if row['theme']!='light':issues.append('theme')
 if any(c['overlapsChat'] for c in row['cards']):issues.append('chat overlap')
 if not row['supportPresent'] or row['supportLabel']!='Falar com o suporte no WhatsApp' or '5511970530923' not in row['supportHref'] or row.get('supportWidth')!=56 or row.get('supportHeight')!=56:issues.append('support link')
 if row['page']=='pagina' and row['width'] in (390,768) and not (row.get('menuOpened') and row.get('menuEscapeClosed') and row.get('menuTrialVisible') and row.get('mobileTrialVisible')):issues.append('menu')
 if row['page']=='pagina' and row['width']==1440 and [ ''.join(c for c in unicodedata.normalize('NFD',label) if unicodedata.category(c)!='Mn') for label in row.get('navLabels',[]) ]!=['Recursos','Telas','Como funciona','Planos','Blog','Duvidas','Entrar','Teste gratis 24h']:issues.append('desktop nav order')
 if row['page']=='pagina' and row['width']==1440 and (row.get('calculatorExample')!='R$ 173,90' or row.get('videoIframesBeforeClick')!=0 or not row.get('videoEmbedAfterClick') or row.get('keyboardCount')!='2' or row.get('keyboardTotal')!='R$ 220,90' or row.get('liveTotal')!='polite' or row.get('counterButtonSize')!=[44,44]):issues.append('interactive check')
 if row['page']=='entrar' and not row.get('formFit'):issues.append('login card width')
 if issues:errors.append((row['page'],row['width'],issues))
 else:print(f"PASS {row['page']} {row['width']}px: light theme, no overflow, support link"+(", chat clear" if row['chatPresent'] else ""))
expected_ids=['TW5Ij1PrOck','d8DC00twzKk','aed02qYmNkE','BYTTCrHVtkI','tfArXzGMQzI','Mh8wCB906Kw']
for row in results:
 if row['page']=='pagina' and row['width']==1440 and (row.get('videoIds')!=expected_ids or row.get('videoCoversLazy')!=6):errors.append(('pagina',1440,['video list']))
if errors:
 for e in errors:print('FAIL',*e)
 raise SystemExit(1)
print('PASS calculator, accessible mobile menu, click-to-play video; dashboard PNGs captured')
