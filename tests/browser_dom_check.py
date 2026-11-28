"""Offline DOM-only UI check. No browser navigation or live API.
Uses actual shipped HTML/CSS/JS with an explicit mock fetch. Not an end-to-end claim.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import shutil
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);a=parser.parse_args()
    out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
    html=(ROOT/'easy/index.html').read_text();html=re.sub(r'<link[^>]+>|<script[^>]+></script>','',html)
    js=(ROOT/'easy/app.js').read_text().replace("const token=location.hash.slice(1);history.replaceState(null,'',location.pathname);", "const token='synthetic-dom-only';")
    css=(ROOT/'easy/style.css').read_text();errors=[];requests=[]
    mock=r'''() => {
    window.calls=[]; window.fetch=async(path,opts={})=>{const data=opts.body?JSON.parse(opts.body):null;window.calls.push({path,data});let obj;
      if(path==='/api/defaults')obj={ok:true,preferences:{}};
      else if(path==='/api/extract')obj={ok:true,name:data.file.name,paragraphs:['本期登记10项任务。','上年同期登记8项任务。'],warnings:[]};
      else if(path==='/api/create'){window.saved=data;obj={ok:true,task_id:'E20261125-123456abcdef',status:'可起草候选稿',prompt:'合成指令：在获准Codex中起草，不代审批。',reminders:[{level:'核对',title:'历史比较不是本期成绩',action:'核对基期与口径。'}]};}
      else obj={ok:false,hint:'offline mock: unsupported'};
      return {ok:obj.ok,json:async()=>obj};};
    }'''
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=shutil.which('chromium'),args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1280,'height':960})
        page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url))
        page.set_content(html);page.add_style_tag(content=css);page.evaluate(mock);page.add_script_tag(content=js)
        assert not page.locator('#authorized').is_checked()
        page.screenshot(path=str(out/'desktop-full.png'),full_page=True)
        page.screenshot(path=str(out/'desktop-top.png'))
        page.locator('summary').filter(has_text='没有文件').click()
        page.locator('#paste_text').fill('合成哨兵');page.locator('#add_paste').click()
        page.wait_for_function("document.querySelector('#message').textContent.includes('先确认')")
        assert page.evaluate("calls.filter(x=>x.path==='/api/extract').length")==0
        page.locator('#authorized').check();page.locator('#non_sensitive').check();page.locator('#route').select_option('approved_codex')
        for k,v in {'title':'合成阶段简报','recipient':'仅界面测试','period_start':'2026-11-01','period_end':'2026-11-22','as_of':'2026-11-25','required_points':'本期和历史分开写。'}.items():page.locator('#'+k).fill(v)
        page.locator('#add_paste').click();page.wait_for_selector('.fact')
        facts=page.locator('.fact');assert facts.count()==2
        facts.nth(0).get_by_label('我已核对这条内容').check()
        facts.nth(1).locator('select').select_option('comparison')
        dates=facts.nth(1).locator('input[type=date]');dates.nth(0).fill('2025-11-01');dates.nth(1).fill('2025-11-22')
        facts.nth(1).get_by_label('我已核对这条内容').check()
        page.locator('#save').click();page.wait_for_selector('#result:not([hidden])')
        saved=page.evaluate('saved')
        assert saved['facts'][1]['role']=='comparison' and saved['facts'][1]['start']=='2025-11-01'
        assert saved['required_points']=='本期和历史分开写。' and all(f['confirmed'] for f in saved['facts'])
        page.screenshot(path=str(out/'result-full.png'),full_page=True)
        mobile=browser.new_page(viewport={'width':390,'height':844},is_mobile=True)
        mobile.on('pageerror',lambda e:errors.append(str(e)))
        mobile.set_content(html);mobile.add_style_tag(content=css);mobile.evaluate(mock);mobile.add_script_tag(content=js)
        assert mobile.evaluate('document.documentElement.scrollWidth <= window.innerWidth+1')
        mobile.screenshot(path=str(out/'mobile-top.png'));mobile.screenshot(path=str(out/'mobile-full.png'),full_page=True)
        assert not errors and not requests
        result={'ok':True,'scope':'offline DOM with mocked fetch; no live HTTP navigation',
                'checks':['permissions unchecked','import blocked before permission','fact controls preserve historical dates','requirements in payload','candidate handoff shown','desktop rendering','mobile no horizontal overflow','no JS errors','no network requests'],
                'live_browser_end_to_end':False,'model_called':False,'http_independently_tested_in_pytest':True}
        (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result,ensure_ascii=False))
        browser.close()

if __name__=='__main__':main()
