"""Optional real Chromium synthetic UI QA. Requires separately prepared Playwright/browser.
Does not install dependencies, use the model, or touch the live task directory.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import shutil
import sys
import threading
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from easy.app import Server
from easy import core


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--browser')
    a=parser.parse_args();out=Path(a.output).absolute()
    if out.exists():raise SystemExit('Use a new output directory.')
    out.mkdir(parents=True);server=Server(tasks=out/'synthetic-tasks')
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    errors=[];external=[];assertions=[]
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,executable_path=a.browser or shutil.which('chromium'),args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':1280,'height':960},accept_downloads=True)
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('request',lambda r:external.append(r.url) if not r.url.startswith(server.origin) else None)
            page.goto(server.url);page.wait_for_selector('#taskform')
            page.screenshot(path=str(out/'desktop.png'),full_page=True)
            assert not page.locator('#authorized').is_checked();assert not page.locator('#non_sensitive').is_checked();assertions.append('permission_defaults_false')
            page.locator('summary').filter(has_text='没有文件').click()
            page.locator('#paste_text').fill('未授权的合成哨兵。');page.locator('#add_paste').click()
            page.wait_for_function("document.querySelector('#message').textContent.includes('先确认')")
            assert not server.tasks.exists();assertions.append('permission_gate_before_import')
            page.locator('#authorized').check();page.locator('#non_sensitive').check();page.locator('#route').select_option('approved_codex')
            for k,v in {'title':'合成测试：阶段核对总结','recipient':'仅供UI测试，不代表实际机关','period_start':'2026-11-01','period_end':'2026-11-22','as_of':'2026-11-25','required_points':'写本期和历史对照，不自动计算比例。'}.items():page.locator('#'+k).fill(v)
            page.locator('#kind').select_option('summary')
            text='本期登记10项任务，完成3项，7项推进中。\n上年同期登记8项任务。'
            page.locator('#paste_text').fill(text);page.locator('#add_paste').click();page.wait_for_selector('.fact')
            facts=page.locator('.fact');assert facts.count()==2;assertions.append('source_paragraphs_visible')
            # Synthetic human-like explicit checks, not production auto-confirmation.
            facts.nth(0).get_by_label('我已核对这条内容').check()
            facts.nth(0).get_by_label('本篇必须写到').check()
            facts.nth(1).locator('select').select_option('comparison')
            dates=facts.nth(1).locator('input[type=date]');dates.nth(0).fill('2025-11-01');dates.nth(1).fill('2025-11-22')
            facts.nth(1).get_by_label('我已核对这条内容').check();facts.nth(1).get_by_label('本篇必须写到').check()
            page.locator('#save').click();page.wait_for_selector('#result:not([hidden])')
            task_id=page.locator('#task_label').inner_text().split('：',1)[1].split('（',1)[0]
            t,folder,h=core.load_task(task_id,server.tasks)
            assert t['facts'][1]['start']=='2025-11-01' and t['spec']['required_points'].startswith('写本期')
            assertions.append('task_requirement_and_comparison_saved')
            assert 'Codex' in page.locator('#prompt').input_value();assertions.append('explicit_model_handoff_not_fake_autowrite')
            c={'schema':'grassroots-candidate/1','task_hash':h,'title':t['spec']['title'],
               'blocks':[{'text':f['quote'],'fact_ids':[f['id']]} for f in t['facts']]}
            delivered=core.deliver_candidate(task_id,c,'Noto Sans CJK SC',server.tasks)
            page.locator('#refresh').click();page.wait_for_selector('.delivery');assertions.append('rendered_candidate_list')
            with page.expect_download() as info:page.get_by_text('下载Word候选稿',exact=True).click()
            download=info.value;download.save_as(str(out/'downloaded-candidate.docx'))
            assert (out/'downloaded-candidate.docx').read_bytes()==(Path(delivered['directory'])/'候选稿.docx').read_bytes()
            assertions.append('protected_download_matches_generated_bytes')
            page.locator('#result').scroll_into_view_if_needed();page.screenshot(path=str(out/'result.png'),full_page=True)
            mobile=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,device_scale_factor=1)
            mobile.goto(server.url);mobile.wait_for_selector('#taskform')
            assert mobile.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1')
            mobile.screenshot(path=str(out/'mobile.png'),full_page=True);assertions.append('mobile_no_horizontal_overflow')
            assert not errors and not external
            assertions.extend(['no_browser_javascript_errors','no_external_browser_requests'])
            browser.close()
        result={'ok':True,'assertions':assertions,'model_called':False,'data':'synthetic','browser':'Linux Chromium',
                'word_wps_gui_tested':False,'codex_live_tested':False,'docx':str(out/'downloaded-candidate.docx')}
        (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(result,ensure_ascii=False))
    finally:server.shutdown();server.server_close();thread.join()

if __name__=='__main__':main()
