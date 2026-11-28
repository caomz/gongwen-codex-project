"""Actual shipped DOM/JS with explicit fake fetch. NOT live browser/server E2E.
Only token initialization is substituted to permit about:blank testing.
No policy modifications, uploads, model calls, or real documents.
"""
import os, re, shutil, json
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright
ROOT=Path(os.environ['GONGWEN_PROJECT']).resolve()
OUT=Path(os.environ.get('GONGWEN_DOM_OUTPUT','/tmp/gongwen-dom-audit'))

@pytest.fixture(scope='module')
def browser():
    OUT.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True,executable_path=shutil.which('chromium'),args=['--no-sandbox'])
        yield b
        b.close()

@pytest.fixture
def page(browser,request):
    p=browser.new_page(viewport={'width':1280,'height':900});p.set_default_timeout(8000)
    html=(ROOT/'easy/index.html').read_text();html=re.sub(r'<link[^>]+>|<script[^>]+></script>','',html)
    js=(ROOT/'easy/app.js').read_text().replace("const token=location.hash.slice(1);history.replaceState(null,'',location.pathname);", "const token='synthetic-offline-audit';")
    errors=[];external=[];p.on('pageerror',lambda e:errors.append(str(e)));p.on('request',lambda r:external.append(r.url))
    p.set_content(html);p.add_style_tag(content=(ROOT/'easy/style.css').read_text())
    p.evaluate(r'''() => {window.calls=[];window.errorOnCreate=false;
        window.fetch=async(path,opts={})=>{const data=opts.body?JSON.parse(opts.body):null;calls.push({path,data});let obj;
        if(path==='/api/defaults')obj={ok:true,preferences:{}};
        else if(path==='/api/extract')obj={ok:true,name:data.file.name,paragraphs:['本期登记10项任务。','未选用的合成补充段落。'],warnings:[]};
        else if(path==='/api/create' && window.errorOnCreate)obj={ok:false,hint:'合成服务错误：统计期间需要核对。'};
        else if(path==='/api/create'){window.saved=data;obj={ok:true,task_id:'E20261125-123456abcdef',status:'可起草候选稿',prompt:'仅合成界面测试。',reminders:[],versions:[]};}
        else obj={ok:false,hint:'unsupported mock path'};
        return {ok:obj.ok,json:async()=>obj};};}''')
    p.add_script_tag(content=js)
    yield p
    p.screenshot(path=str(OUT/(request.node.name+'.png')),full_page=False)
    (OUT/(request.node.name+'.json')).write_text(json.dumps({'calls':p.evaluate('calls'),'errors':errors,'external_requests':external},ensure_ascii=False,indent=2))
    assert errors==[] and external==[]
    p.close()

def allow(p,route='approved_codex'):
    p.locator('#authorized').check();p.locator('#non_sensitive').check()
    if route:p.locator('#route').select_option(route)

def form(p):
    for k,v in {'title':'合成页面任务','recipient':'只供测试','period_start':'2026-11-01','period_end':'2026-11-22','as_of':'2026-11-25'}.items():
        p.locator('#'+k).fill(v)

def import_synthetic(p):
    p.locator('summary').filter(has_text='没有文件').click();p.locator('#paste_text').fill('合成正文');p.locator('#add_paste').click()
    p.wait_for_function("document.querySelector('.fact') || (document.querySelector('#message').textContent && !document.querySelector('#message').hidden)")

def test_U01_default_permissions_unchecked(page):
    assert not page.locator('#authorized').is_checked() and not page.locator('#non_sensitive').is_checked()

def test_U02_import_blocked_before_permission(page):
    page.locator('summary').filter(has_text='没有文件').click();page.locator('#paste_text').fill('合成正文');page.locator('#add_paste').click()
    page.wait_for_function("document.querySelector('#message').textContent.includes('先确认')")
    assert not page.evaluate("calls.some(x=>x.path==='/api/extract')")

def test_U03_require_chosen_processing_route_before_import(page):
    allow(page,route=None);import_synthetic(page)
    assert not page.evaluate("calls.some(x=>x.path==='/api/extract')"),'Import allowed although the route named in permission statement is unset'

def test_U04_route_change_requires_fresh_authorization(page):
    allow(page,'approved_local');page.locator('#route').select_option('approved_codex')
    assert not page.locator('#authorized').is_checked(),'Local-processing authorization silently retained for Codex route'

def test_U05_fact_date_change_requires_reconfirmation(page):
    allow(page);form(page);import_synthetic(page)
    f=page.locator('.fact').first;f.get_by_label('我已核对这条内容').check()
    f.locator('input[type=date]').first.fill('2026-11-02');f.locator('input[type=date]').first.press('Tab')
    assert not f.get_by_label('我已核对这条内容').is_checked(),'Checked status retained after fact time changed'

def test_U06_fact_role_change_does_clear_confirmation(page):
    allow(page);form(page);import_synthetic(page)
    f=page.locator('.fact').first;f.get_by_label('我已核对这条内容').check();f.locator('select').select_option('comparison')
    assert not f.get_by_label('我已核对这条内容').is_checked()
    assert f.locator('input[type=date]').first.input_value()==''

def test_U07_user_requirements_and_deselection_transmit(page):
    allow(page);form(page);import_synthetic(page)
    page.locator('#required_points').fill('必须说明目前进展。')
    page.locator('.fact').first.get_by_label('我已核对这条内容').check()
    page.locator('.fact').nth(1).get_by_label('本次使用').uncheck()
    page.locator('#save').click();page.wait_for_selector('#result:not([hidden])')
    saved=page.evaluate('saved');assert len(saved['facts'])==1 and saved['required_points']=='必须说明目前进展。'

def test_U08_submission_error_should_be_in_view(page):
    allow(page);form(page);import_synthetic(page);page.evaluate('window.errorOnCreate=true')
    page.locator('#save').scroll_into_view_if_needed();page.locator('#save').click()
    page.wait_for_function("document.querySelector('#message').textContent.includes('合成服务错误')")
    metrics=page.locator('#message').evaluate('(e)=>({top:e.getBoundingClientRect().top,bottom:e.getBoundingClientRect().bottom,height:innerHeight})')
    assert metrics['bottom']>0 and metrics['top']<metrics['height'],f'Error is offscreen after submit: {metrics}'

def test_U09_page_has_way_to_reopen_saved_task(page):
    names=[e.inner_text() for e in page.locator('button,summary,a,label').all()]
    assert any(any(word in n for word in ['打开已有任务','继续上次任务','我的任务','历史任务','打开任务编号']) for n in names), 'No task reopening control exposed in delivered UI'

def test_U10_mobile_has_no_horizontal_overflow(page):
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')

# New independent UI regressions. Fetch remains explicitly mocked.
def test_N01_end_date_change_invalidates_only_edited_fact(page):
    allow(page);form(page);import_synthetic(page)
    facts=page.locator('.fact');facts.nth(0).get_by_label('我已核对这条内容').check();facts.nth(1).get_by_label('我已核对这条内容').check()
    facts.nth(0).locator('input[type=date]').nth(1).fill('2026-11-20')
    assert not facts.nth(0).get_by_label('我已核对这条内容').is_checked()
    assert facts.nth(1).get_by_label('我已核对这条内容').is_checked()


def test_N02_rule_edit_clears_rule_confirmation(page):
    allow(page);form(page);import_synthetic(page)
    page.locator('summary').filter(has_text='确实要引用').click();page.locator('#add_rule').click()
    r=page.locator('.rule');r.get_by_label('我已核对原文、适用范围和适用时点').check()
    r.locator('textarea').first.fill('改动规则内容。')
    assert not r.get_by_label('我已核对原文、适用范围和适用时点').is_checked()


def history_mock(page):
    page.evaluate(r'''() => {const prev=window.fetch;window.fetch=async(path,opts={})=>{
      let obj;const tid='E20261125-123456abcdef';
      if(path.startsWith('/api/tasks'))obj={ok:true,tasks:[{task_id:tid,title:'合成已存任务',status:'待核对',available:true}],next_offset:null};
      else if(path.startsWith('/api/status'))obj={ok:true,task_id:tid,status:'可起草候选稿',prompt:'合成指令。',reminders:[],versions:[{version:'V20261125000000-12345678',status:'文件异常',available:false},{version:'V20261125000001-abcdef12',status:'候选稿待人工检查',available:true}]};
      else if(path.startsWith('/api/resume'))obj={ok:true,task_id:tid,hint:'已载入旧任务，授权须重新确认，保存为新任务。',payload:{title:'合成已存任务',recipient:'只供测试',kind:'brief',target_chars:600,period_start:'2026-11-01',period_end:'2026-11-22',as_of:'2026-11-25',required_points:'明确要求。',unit_requirements:'',style_requirements:'',unknowns:'',route:'approved_codex',structure:'plain',authorized:false,non_sensitive:false,sources:[{name:'原件.txt',content_b64:'eA=='}],facts:[{source:0,paragraph:0,role:'current',start:'2026-11-01',end:'2026-11-22',confirmed:true,must_include:true}],rules:[]},extracted:[{name:'原件.txt',paragraphs:['本期登记10项任务。','不提供模型的原文。'],warnings:[]}]};
      else return prev(path,opts);
      calls.push({path,data:opts.body?JSON.parse(opts.body):null});return {ok:true,json:async()=>obj};};}''')


def test_N03_history_can_resume_without_restoring_permission(page):
    history_mock(page);page.locator('#list_tasks').click();page.get_by_role('button',name='继续编辑为新任务',exact=True).first.click()
    page.wait_for_function("document.querySelector('#title').value==='合成已存任务'")
    assert not page.locator('#authorized').is_checked() and not page.locator('#non_sensitive').is_checked()
    assert page.locator('.fact').count()==2
    assert page.locator('.fact').first.get_by_label('本次使用').is_checked()
    assert not page.locator('.fact').nth(1).get_by_label('本次使用').is_checked()
    assert page.locator('#structure').input_value()=='plain'


def test_N04_broken_version_does_not_offer_download_or_hide_good_version(page):
    history_mock(page);page.locator('#list_tasks').click();page.get_by_role('button',name='继续查看／下载').click()
    page.wait_for_selector('#result:not([hidden])')
    versions=page.locator('#deliveries .delivery');assert versions.count()==2
    assert versions.first.locator('button').count()==0
    assert versions.nth(1).get_by_role('button',name='下载Word候选稿').count()==1


def test_N05_structure_choice_transmits(page):
    allow(page);form(page);import_synthetic(page);page.locator('#structure').select_option('plain')
    page.locator('#save').click();page.wait_for_selector('#result:not([hidden])')
    assert page.evaluate('saved.structure')=='plain'


def test_N06_route_change_preserves_unchanged_fact_check_but_revokes_authorization(page):
    allow(page);form(page);import_synthetic(page);page.locator('.fact').first.get_by_label('我已核对这条内容').check()
    page.locator('#route').select_option('approved_local')
    assert not page.locator('#authorized').is_checked() and not page.locator('#non_sensitive').is_checked()
    assert page.locator('.fact').first.get_by_label('我已核对这条内容').is_checked()


def test_N07_no_business_data_written_to_browser_storage(page):
    # Only session token is persisted. This is a static complement, not a real storage audit.
    script=(ROOT/'easy/app.js').read_text()
    assert "sessionStorage.setItem('gongwen-session'" in script
    assert 'localStorage.setItem' not in script
    assert script.count('sessionStorage.setItem(')==2


def test_N08_invalid_reconnect_does_not_make_remote_request(page):
    page.locator('summary').filter(has_text='会话失效').click();page.locator('#session_link').fill('not-a-valid-token');page.locator('#reconnect').click()
    page.wait_for_function("document.querySelector('#message').textContent.includes('会话口令')")
    assert not page.evaluate("calls.some(c=>c.path.includes('not-a-valid-token'))")
