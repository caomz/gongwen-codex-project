"""Rebuild managed data from local originals; hashes alone are not an attestation.
Never exports originals. No signatures, user identity or source-truth claims.
"""
import base64
from pathlib import Path


def validate_saved_task(t,task_id,folder):
    from . import core as c
    try:
        if not isinstance(t,dict) or t.get('schema')!='grassroots-task/1' or t.get('id')!=task_id:
            c.fail('TASK_CHANGED','任务格式或编号不匹配，请重新保存。')
        if t.get('official_approval') is not False or not isinstance(t.get('created_at'),str):
            c.fail('TASK_CHANGED','任务状态不正确；本工具不产生正式审批。')
        permission=t['permission'];c.check_permission(permission);c.check_route(permission)
        if permission.get('identity_verified') is not False:c.fail('TASK_CHANGED','本工具不能认证操作者身份。')
        sources=t['sources'];facts=t['facts'];rules=t['rules']
        if not isinstance(sources,list) or not isinstance(facts,list) or not isinstance(rules,list):raise ValueError
        expected_paths=set()
        for i,s in enumerate(sources,1):
            if not isinstance(s,dict):raise ValueError
            name=c.text(s.get('name'),'文件名',120)
            expected=f'sources/S{i}'+Path(name).suffix.lower()
            if s.get('snapshot')!=expected or s.get('id')!=f'S{i}':raise ValueError
            expected_paths.add(expected)
        c.verify_snapshot(folder,expected_paths)
        p={**t['spec'],**{k:permission[k] for k in ('route','authorized','non_sensitive')},'sources':[],'facts':[],'rules':[]}
        ids={s['id']:i for i,s in enumerate(sources)}
        for s in sources:
            p['sources'].append({'name':s['name'],'content_b64':base64.b64encode((folder/s['snapshot']).read_bytes()).decode('ascii')})
        for f in facts:
            p['facts'].append({'source':ids[f['source_id']],**{k:f[k] for k in ('paragraph','role','start','end','confirmed','must_include')}})
        for r in rules:
            p['rules'].append({'source':ids[r['source_id']],**{k:r[k] for k in ('text','quote','valid_from','valid_until','applies_on','reason','confirmed')}})
        rebuilt,_=c._prepare_task(p,task_id=task_id,created_at=t['created_at'])
        for s in rebuilt['sources']:s['snapshot']='sources/'+s['id']+Path(s['name']).suffix.lower()
        # Legacy v0.2.0 lacked explicit structure; derive its documented default.
        actual_spec=dict(t['spec']);actual_spec.setdefault('structure',c.article_structure(actual_spec))
        if actual_spec!=rebuilt['spec'] or any(t[k]!=rebuilt[k] for k in ('facts','sources','rules','permission')):
            c.fail('TASK_SOURCE_MISMATCH','事实、规则或任务快照与原件不一致，重算指纹不能替代重新核对。')
        # Regenerate core local notes only for post-structure snapshots. Original
        # v0.2.0 notes do not include the adopted-structure line.
        notes={'核对与提醒.md':c.reminder_markdown(t),'提纲.md':c.outline(t)}
        if 'structure' in t['spec']:notes['任务单.md']=c.task_markdown(t)
        if any((folder/name).read_text(encoding='utf-8')!=value for name,value in notes.items()):
            c.fail('TASK_NOTE_CHANGED','任务说明与已保存数据不一致，请另存任务而非直接编辑快照。')
    except c.EasyError:raise
    except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):
        c.fail('TASK_CHANGED','已保存任务结构或来源关联损坏，已阻止读取；请联系维护人员保留原件检查。')


def validate_saved_delivery(t,h,candidate,report,folder,validation,task_id,tasks,ancestors):
    from . import core as c
    try:
        if report.get('schema') not in ('grassroots-delivery/1','grassroots-delivery/2') or report.get('validation')!=validation:
            c.fail('DELIVERY_CHANGED','候选校验说明与实际检查不一致，不能以改指纹追认。')
        for k in ('word_wps_verified','model_quality_verified'):
            if report.get(k) is not False:c.fail('APPROVAL','本工具未完成办公软件或模型质量认证，不能声称已验证。')
        if report.get('docx_structure_passed') is not True or report.get('source_text_matches') is not True:
            c.fail('DELIVERY_CHANGED','交付检查状态不一致。')
        font=c.text(report.get('preview_font'),'预览字体',200)
        if c.json_read((folder/'document.json').read_bytes())!=c.document_payload(t,candidate,font):
            c.fail('DELIVERY_CHANGED','排版输入不属于这份候选稿。')
        for name,expected in c.supporting_documents(t,candidate,h).items():
            if name=='内容审校清单.md':continue # old versions may not have this worksheet
            if (folder/name).read_text(encoding='utf-8')!=expected:
                c.fail('SUPPORTING_CHANGED','逐段依据、修改说明或提醒与原稿/候选不一致，不能继续下载。')
        generated=c.json_read((folder/'候选稿.report.json').read_bytes())
        if not isinstance(generated,dict) or generated.get('full_compliance_certified') is not False:
            c.fail('DELIVERY_CHANGED','生成报告格式或认证状态异常。')
        if generated.get('input_file_sha256')!=c.digest((folder/'document.json').read_bytes()):
            c.fail('DELIVERY_CHANGED','生成报告的输入对应关系不正确。')
        if generated.get('output_sha256')!=c.digest((folder/'候选稿.docx').read_bytes()):
            c.fail('OUTPUT_MISMATCH','生成报告与Word文件不一致，请保留文件检查而非重算指纹。')
        rev=candidate.get('revision')
        if 'revision' in candidate and (not isinstance(rev,dict) or not rev):c.fail('REVISION','修订记录无效。')
        if report.get('revision')!=rev:c.fail('REVISION','报告与候选的修订记录不一致。')
        if rev:
            if set(rev)!={'version','block_index','reason'}:c.fail('REVISION','修订记录格式无效。')
            parent_report,parent=c.load_delivery(task_id,rev['version'],tasks,_ancestors=ancestors)
            previous,_=c.read_verified_candidate(parent_report,parent,h)
            idx=rev['block_index'];c.text(rev['reason'],'修改原因',1000)
            if type(idx) is not int or not 0<=idx<len(candidate['blocks']) or len(previous['blocks'])!=len(candidate['blocks']):
                c.fail('REVISION_SCOPE','修订范围与前版不一致。')
            if any(a!=b for i,(a,b) in enumerate(zip(previous['blocks'],candidate['blocks'])) if i!=idx):
                c.fail('REVISION_SCOPE','存在未经本次指定的段落修改。')
    except c.EasyError:raise
    except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):
        c.fail('DELIVERY_FORMAT','交付记录损坏，已隔离此版本，不影响其他完整版本。')
