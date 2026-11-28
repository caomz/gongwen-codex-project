"""v0.2.3 DOM scenarios, explicit fake API; not live browser/server E2E."""
import pytest
from browser_repair_acceptance import browser,page,allow,form,import_synthetic
from browser_followup_acceptance import save_task


def delayed_status(p):
    p.evaluate("""() => {const old=window.fetch;window.statusResolvers={};window.fetch=(path,o)=>path.startsWith('/api/status')?new Promise(resolve=>{const id=new URL(path,'http://local').searchParams.get('id');window.statusResolvers[id]=()=>resolve({ok:true,json:async()=>({ok:true,task_id:id,status:'可起草候选稿',prompt:'合成指令 '+id,reminders:[],versions:[]})})}):old(path,o)}""")

@pytest.fixture(autouse=True)
def short_wait(page):
    page.set_default_timeout(2500)

A='E20261125-aaaaaaaaaaaa'
B='E20261125-bbbbbbbbbbbb'

def open_delayed(p,tid):
    if not p.locator('#task_id').is_visible():p.get_by_text('打开任务编号',exact=True).click()
    p.locator('#task_id').fill(tid);p.locator('#open_task').click()
    p.wait_for_function('(id)=>Boolean(window.statusResolvers[id])',arg=tid)

def test_S01_out_of_order_task_views_do_not_replace_last_choice(page):
    delayed_status(page);open_delayed(page,A);open_delayed(page,B)
    page.evaluate('(id)=>window.statusResolvers[id]()',B);page.wait_for_function('(id)=>document.querySelector("#task_label").textContent.includes(id)',arg=B)
    page.evaluate('(id)=>window.statusResolvers[id]()',A);page.wait_for_timeout(80)
    assert B in page.locator('#task_label').inner_text()

def test_S02_new_blank_task_cancels_pending_old_view(page):
    delayed_status(page);open_delayed(page,A);page.locator('#new_task').click()
    page.evaluate('(id)=>window.statusResolvers[id]()',A);page.wait_for_timeout(80)
    assert page.locator('#result').is_hidden()

def test_S03_pending_refresh_cannot_restore_result_after_new_task(page):
    save_task(page);delayed_status(page);page.locator('#refresh').click()
    tid='E20261125-123456abcdef';page.wait_for_function('(id)=>Boolean(window.statusResolvers[id])',arg=tid)
    page.locator('#new_task').click();page.evaluate('(id)=>window.statusResolvers[id]()',tid);page.wait_for_timeout(80)
    assert page.locator('#result').is_hidden()

def test_S04_source_can_be_removed_without_resetting_other_facts(page):
    allow(page);form(page);import_synthetic(page)
    page.locator('#paste_text').fill('第二份合成材料');page.locator('#add_paste').click();page.wait_for_function('document.querySelectorAll(".source").length===2')
    page.locator('.source').nth(1).locator('.fact').first.get_by_label('我已核对这条内容').check()
    page.once('dialog',lambda d:d.accept());page.locator('.source').first.get_by_role('button',name='移除这份资料',exact=True).click()
    assert page.locator('.source').count()==1
    assert page.locator('.fact').first.get_by_label('我已核对这条内容').is_checked()
    page.locator('#save').click();page.wait_for_selector('#result:not([hidden])')
    assert all(f['source']==0 for f in page.evaluate('saved.facts')) and len(page.evaluate('saved.sources'))==1

def test_S05_removing_source_also_removes_only_its_rules(page):
    allow(page);form(page);import_synthetic(page)
    page.locator('#paste_text').fill('第二份合成材料');page.locator('#add_paste').click();page.wait_for_function('document.querySelectorAll(".source").length===2')
    page.locator('summary').filter(has_text='确实要引用').click();page.locator('#add_rule').click();page.locator('#add_rule').click()
    page.locator('.rule').nth(0).locator('select').select_option('0')
    page.locator('.rule').nth(1).locator('select').select_option('1')
    page.locator('.rule').nth(1).get_by_label('我已核对原文、适用范围和适用时点').check()
    page.once('dialog',lambda d:d.accept());page.locator('.source').first.get_by_role('button',name='移除这份资料',exact=True).click()
    assert page.locator('.rule').count()==1 and page.locator('.rule select').input_value()=='0'
    assert page.locator('.rule').get_by_label('我已核对原文、适用范围和适用时点').is_checked()

def test_S06_adding_source_updates_existing_rule_choices(page):
    allow(page);form(page);import_synthetic(page)
    page.locator('summary').filter(has_text='确实要引用').click();page.locator('#add_rule').click()
    page.locator('#paste_text').fill('另一个依据来源');page.locator('#add_paste').click();page.wait_for_function('document.querySelectorAll(".source").length===2')
    assert page.locator('.rule select option').count()==2

def test_S07_cancel_remove_preserves_data_and_confirmations(page):
    allow(page);form(page);import_synthetic(page)
    page.locator('.fact').first.get_by_label('我已核对这条内容').check()
    page.once('dialog',lambda d:d.dismiss());page.locator('.source').first.get_by_role('button',name='移除这份资料',exact=True).click()
    assert page.locator('.source').count()==1 and page.locator('.fact').first.get_by_label('我已核对这条内容').is_checked()

def test_S08_last_source_removed_cannot_submit_empty_task(page):
    allow(page);form(page);import_synthetic(page)
    page.once('dialog',lambda d:d.accept());page.locator('.source').first.get_by_role('button',name='移除这份资料',exact=True).click()
    page.locator('#save').click();page.wait_for_function('!document.querySelector("#message").hidden')
    assert not page.evaluate("calls.some(x=>x.path==='/api/create')")

def test_S09_old_task_failure_does_not_overwrite_new_view_message(page):
    delayed_status(page);open_delayed(page,A)
    # Current request is replaced by another task selection before old rejection.
    page.evaluate("""() => {const old=window.fetch;window.fetch=(path,o)=>path.includes('bbbbbbbbbbbb')?Promise.resolve({ok:true,json:async()=>({ok:true,task_id:'E20261125-bbbbbbbbbbbb',status:'待核对',prompt:'新任务',reminders:[],versions:[]})}):old(path,o)}""")
    page.locator('#task_id').fill(B);page.locator('#open_task').click();page.wait_for_function('(id)=>document.querySelector("#task_label").textContent.includes(id)',arg=B)
    page.evaluate('(id)=>window.statusResolvers[id]()',A);page.wait_for_timeout(80)
    assert B in page.locator('#task_label').inner_text()

def test_S10_superseded_network_error_is_not_shown_as_current_error(page):
    page.evaluate("""() => {const old=window.fetch;window.fetch=(path,o)=>path.startsWith('/api/status')?new Promise((resolve,reject)=>{window.rejectOld=()=>reject(new Error('旧请求失败'))}):old(path,o)}""")
    page.get_by_text('打开任务编号',exact=True).click();page.locator('#task_id').fill(A);page.locator('#open_task').click()
    page.wait_for_function("typeof window.rejectOld==='function'")
    page.locator('#new_task').click();page.evaluate('window.rejectOld()');page.wait_for_timeout(80)
    assert '旧请求失败' not in page.locator('#message').inner_text()
    assert page.locator('#result').is_hidden()

def test_S11_last_requested_resume_wins(page):
    from browser_repair_acceptance import history_mock
    history_mock(page)
    page.evaluate("""() => {const old=window.fetch;window.resumeResolvers={};window.fetch=async(path,o)=>{if(!path.startsWith('/api/resume'))return old(path,o);const original=await old(path,o),obj=await original.json();const id=new URL(path,'http://local').searchParams.get('id');obj.payload.title=id;return new Promise(resolve=>{window.resumeResolvers[id]=()=>resolve({ok:true,json:async()=>obj})})}}""")
    page.get_by_text('打开任务编号',exact=True).click()
    for tid in (A,B):
        page.locator('#task_id').fill(tid);page.locator('#resume_task').click();page.wait_for_function('(id)=>Boolean(window.resumeResolvers[id])',arg=tid)
    page.evaluate('(id)=>window.resumeResolvers[id]()',B);page.wait_for_function('(id)=>document.querySelector("#title").value===id',arg=B)
    page.evaluate('(id)=>window.resumeResolvers[id]()',A);page.wait_for_timeout(80)
    assert page.locator('#title').input_value()==B
    assert not page.locator('#authorized').is_checked()

def test_S12_source_removal_marks_saved_task_as_unsaved(page):
    save_task(page)
    page.once('dialog',lambda d:d.accept());page.locator('.source').first.get_by_role('button',name='移除这份资料',exact=True).click()
    assert page.locator('#copy_prompt').is_disabled()
    assert '未保存' in page.locator('#draft_notice').inner_text()
