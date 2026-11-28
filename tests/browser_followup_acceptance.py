"""Additional real DOM checks with the inherited explicit mock API, not live E2E."""
from browser_repair_acceptance import browser,page,allow,form,import_synthetic


def save_task(p):
    allow(p);form(p);import_synthetic(p)
    p.locator('.fact').first.get_by_label('我已核对这条内容').check()
    p.locator('.fact').nth(1).get_by_label('本次使用').uncheck()
    p.locator('#save').click();p.wait_for_selector('#result:not([hidden])')


def test_F01_edit_after_save_disables_stale_prompt(page):
    save_task(page)
    assert page.locator('#copy_prompt').is_enabled()
    page.locator('#title').fill('已改标题但尚未另存')
    assert page.locator('#copy_prompt').is_disabled()
    assert '未保存' in page.locator('#draft_notice').inner_text()


def test_F02_new_task_clears_authorization_and_source_selection(page):
    allow(page);form(page);import_synthetic(page)
    page.once('dialog',lambda d:d.accept())
    page.locator('#new_task').click()
    assert not page.locator('#authorized').is_checked()
    assert not page.locator('#non_sensitive').is_checked()
    assert page.locator('#route').input_value()=='' and page.locator('#title').input_value()==''
    assert page.locator('.fact').count()==0
    assert page.locator('#result').is_hidden()


def test_F03_cancel_new_task_preserves_unsaved_form(page):
    allow(page);form(page);import_synthetic(page)
    page.once('dialog',lambda d:d.dismiss())
    page.locator('#new_task').click()
    assert page.locator('#title').input_value()=='合成页面任务' and page.locator('.fact').count()==2


def test_F04_inflight_import_is_discarded_after_route_change(page):
    allow(page);form(page)
    page.evaluate("""() => {const old=window.fetch;window.fetch=(path,o)=>path==='/api/extract'?new Promise(resolve=>{window.finishExtract=()=>resolve({ok:true,json:async()=>({ok:true,name:'合成.txt',paragraphs:['不应加入的旧链路资料'],warnings:[]})})}):old(path,o)}""")
    page.locator('summary').filter(has_text='没有文件').click();page.locator('#paste_text').fill('合成资料');page.locator('#add_paste').click()
    page.wait_for_function("typeof window.finishExtract === 'function'")
    page.locator('#route').select_option('approved_local')
    page.evaluate('window.finishExtract()')
    page.wait_for_function("document.querySelector('#message').textContent.includes('改变')")
    assert page.locator('.fact').count()==0


def test_F05_typing_during_save_does_not_fake_saved_state(page):
    allow(page);form(page);import_synthetic(page)
    page.evaluate("""() => {const old=window.fetch;window.fetch=(path,o)=>path==='/api/create'?new Promise(resolve=>{window.finishCreate=()=>resolve({ok:true,json:async()=>({ok:true,task_id:'E20261125-123456abcdef',status:'可起草候选稿',prompt:'旧版本的合成指令',reminders:[],versions:[]})})}):old(path,o)}""")
    page.locator('#save').click();page.wait_for_function("typeof window.finishCreate === 'function'")
    page.locator('#title').fill('请求已发出后输入的新标题')
    page.evaluate('window.finishCreate()');page.wait_for_selector('#result:not([hidden])')
    assert page.locator('#title').input_value()=='请求已发出后输入的新标题'
    assert page.locator('#copy_prompt').is_disabled()


def test_F06_resave_resolves_dirty_notice(page):
    save_task(page);page.locator('#title').fill('修改后的合成标题')
    assert page.locator('#copy_prompt').is_disabled()
    page.locator('#save').click();page.wait_for_function("!document.querySelector('#copy_prompt').disabled")
    assert page.locator('#draft_notice').is_hidden()


def test_F07_pending_import_blocks_premature_save(page):
    allow(page);form(page)
    page.evaluate("""() => {const old=window.fetch;window.fetch=(path,o)=>path==='/api/extract'?new Promise(resolve=>{window.finishExtract=()=>resolve({ok:true,json:async()=>({ok:true,name:'合成.txt',paragraphs:['合成资料'],warnings:[]})})}):old(path,o)}""")
    page.locator('summary').filter(has_text='没有文件').click();page.locator('#paste_text').fill('合成资料');page.locator('#add_paste').click()
    page.wait_for_function("typeof window.finishExtract === 'function'");page.locator('#save').click()
    page.wait_for_function("document.querySelector('#message').textContent.includes('导入')")
    assert not page.evaluate("calls.some(x=>x.path==='/api/create')")
    page.evaluate('window.finishExtract()');page.wait_for_selector('.fact')


def test_F08_rule_addition_marks_existing_task_as_unsaved(page):
    save_task(page)
    page.locator('summary').filter(has_text='确实要引用').click();page.locator('#add_rule').click()
    assert page.locator('#copy_prompt').is_disabled()
