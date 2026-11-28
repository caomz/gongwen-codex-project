"""v0.4.1 adversarial and positive controls. Synthetic, no cloud, no font distribution."""
import base64
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile
import pytest

from test_builtin_resources import (lr,op,local_root,package_root,make_font,
    supply_inventory,fake_wheel,refresh,bundle)
from test_repairs import create, payload
from easy import core, font_gate


def mutate_zip(path, edit, rebuild_record=False):
    with zipfile.ZipFile(path) as z:files={n:z.read(n) for n in z.namelist()}
    edit(files)
    if rebuild_record:
        record=next(n for n in files if n.endswith('.dist-info/RECORD'))
        out=io.StringIO();writer=csv.writer(out,lineterminator='\n')
        for n,raw in files.items():
            if n==record or n in (record+'.jws',record+'.p7s'):continue
            writer.writerow([n,'sha256='+base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b'=').decode(),len(raw)])
        writer.writerow([record,'','']);files[record]=out.getvalue().encode()
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_STORED) as z:
        for n,raw in files.items():z.writestr(n,raw)


@pytest.mark.parametrize('missing',sorted(lr.REQUIRED_RESOURCES))
def test_each_core_resource_requires_registration(local_root,missing):
    p=local_root/'resources/catalog.json';value=lr.json_read(p)
    value['files']=[r for r in value['files'] if r['path']!=missing];lr.save_json(p,value,replace=True)
    assert not lr.catalog_check(local_root)['ok']
    with pytest.raises(lr.ResourceError):lr.asset('writing/elements.json',local_root)


@pytest.mark.parametrize('path',['../private.json','writing/../writing/elements.json','unregistered.json','/tmp/private.json'])
def test_asset_never_reads_unregistered_path(local_root,path):
    with pytest.raises(lr.ResourceError,match='RESOURCE_UNREGISTERED'):lr.asset(path,local_root)


def test_resource_decode_uses_same_hashed_bytes(local_root,monkeypatch):
    real=lr.read_bytes;path=local_root/'resources/writing/elements.json';old=path.read_bytes();count=[]
    def change_after_read(p,*args,**kwargs):
        raw=real(p,*args,**kwargs)
        if Path(p)==path:
            count.append(True);path.write_text('{"changed_after_read":true}')
        return raw
    monkeypatch.setattr(lr,'read_bytes',change_after_read)
    assert lr.asset('writing/elements.json',local_root)==json.loads(old)
    assert len(count)==1
    assert not lr.catalog_check(local_root)['ok']


def test_changed_explicit_name_cannot_be_directly_selected(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf','Noto Sans CJK SC');supply_inventory(monkeypatch,f)
    lr.bind_font('preview',f,'Noto Sans CJK SC',ack_license=True,root=local_root)
    f.write_bytes(f.read_bytes()+b'CHANGED')
    assert not lr.font_check(family='Noto Sans CJK SC',root=local_root)['ok']
    with pytest.raises(lr.ResourceError,match='FONT_CHANGED'):
        lr.preview_text_evidence('Noto Sans CJK SC','中文',root=local_root)
    monkeypatch.setattr(core,'ROOT',local_root);assert core.installed_preview_fonts()==[]


def test_alias_cannot_bypass_changed_binding(local_root,tmp_path,monkeypatch):
    from fontTools.ttLib import TTFont
    f=make_font(tmp_path/'a.ttf','Noto Sans CJK SC')
    font=TTFont(f);font['name'].setName('合成别名',1,3,1,2052);font.save(f);font.close()
    supply_inventory(monkeypatch,f)
    lr.bind_font('preview',f,'Noto Sans CJK SC',ack_license=True,root=local_root)
    f.write_bytes(f.read_bytes()+b'CHANGED')
    assert lr.font_check(family='合成别名',root=local_root)['fonts']['preview']['reason']=='FONT_CHANGED'


@pytest.mark.parametrize('invalid',[{},None,[],{'family':'Noto Sans CJK SC'}])
def test_broken_binding_never_silently_falls_back(local_root,tmp_path,monkeypatch,invalid):
    f=make_font(tmp_path/'a.ttf','Noto Sans CJK SC');supply_inventory(monkeypatch,f)
    lr.save_json(local_root/'.local-resources/fonts.json',{'schema':'local-font-links/1','bindings':{'preview':invalid}})
    with pytest.raises(lr.ResourceError,match='FONT_REGISTRY'):
        lr.font_check(family='Noto Sans CJK SC',root=local_root)


@pytest.mark.parametrize('part',['title','body','page'])
def test_exact_output_glyphs_required(local_root,tmp_path,monkeypatch,part):
    _,_,t,_,_,c=create(tmp_path)
    c['title']='测试标题篇';c['blocks'][0]['text']='本期登记10项任务。'
    sample=font_gate.sample_text(t,c)
    target={'title':'篇','body':'登','page':'—'}[part]
    chars=''.join(x for x in sample if x!=target)
    f=make_font(tmp_path/'a.ttf','Noto Sans CJK SC',chars);supply_inventory(monkeypatch,f)
    monkeypatch.setattr(core,'ROOT',local_root)
    with pytest.raises(core.EasyError,match='FONT_GLYPHS'):font_gate.check(t,c,'Noto Sans CJK SC')


def test_missing_glyph_stops_real_delivery_before_directory(tmp_path):
    tasks,r,_,folder,_,c=create(tmp_path,payload('本期登记10项任务，标记\U00031350。'))
    with pytest.raises(core.EasyError,match='FONT_GLYPHS'):
        core.deliver_candidate(r['task_id'],c,'Noto Sans CJK SC',tasks)
    assert not (folder/'deliveries').exists()


def test_real_delivery_records_bound_font_evidence(tmp_path):
    tasks,r,t,_,h,c=create(tmp_path)
    out=core.deliver_candidate(r['task_id'],c,'Noto Sans CJK SC',tasks)
    report,d=core.load_delivery(r['task_id'],out['version'],tasks)
    ev=report['font_evidence'];assert report['schema']=='grassroots-delivery/2'
    assert ev['candidate_sha256']==report['candidate_sha256']
    assert ev['document_sha256']==core.digest((d/'document.json').read_bytes())
    assert ev['text_sha256']==core.digest(font_gate.sample_text(t,c).encode())
    assert ev['sample_covered'] and not ev['application_render_verified'] and not ev['license_verified']
    assert 'path' not in ev and 'sample' not in ev


@pytest.mark.parametrize('field',['text_sha256','document_sha256','candidate_sha256','face_index','file_sha256','application_render_verified'])
def test_forged_font_evidence_fields_rejected(tmp_path,field):
    _,_,t,_,_,c=create(tmp_path);ev=font_gate.check(t,c,'Noto Sans CJK SC')
    ev[field]=True if field=='application_render_verified' else (-1 if field=='face_index' else 'invalid')
    with pytest.raises(core.EasyError,match='FONT_EVIDENCE'):
        font_gate.validate_saved(t,c,{'preview_font':'Noto Sans CJK SC','font_evidence':ev})


def test_font_change_during_generation_stops_publication(tmp_path,monkeypatch):
    tasks,r,t,folder,_,c=create(tmp_path);real=font_gate.check;calls=[]
    def change(*args):
        value=real(*args);calls.append(True)
        if len(calls)>1:value['file_sha256']='f'*64
        return value
    monkeypatch.setattr(font_gate,'check',change)
    with pytest.raises(core.EasyError,match='FONT_CHANGED'):
        core.deliver_candidate(r['task_id'],c,'Noto Sans CJK SC',tasks)
    assert not list((folder/'deliveries').iterdir())


@pytest.mark.parametrize('problem',['empty','missing_self','missing_file','duplicate','bad_size','weak_hash','bad_hash','signed_in_record','extra_entry','columns','padded_hash'])
def test_invalid_record_rejected(tmp_path,problem):
    p=fake_wheel(tmp_path/'incoming');record='alpha_demo-1.0.dist-info/RECORD'
    def mutate(files):
        rows=list(csv.reader(io.StringIO(files[record].decode())))
        if problem=='empty':rows=[]
        elif problem=='missing_self':rows=[r for r in rows if r[0]!=record]
        elif problem=='missing_file':rows=rows[1:]
        elif problem=='duplicate':rows.append(rows[0])
        elif problem=='bad_size':rows[0][2]=str(int(rows[0][2])+1)
        elif problem=='weak_hash':rows[0][1]='sha1='+'A'*27
        elif problem=='bad_hash':rows[0][1]='sha256='+'A'*43
        elif problem=='signed_in_record':files[record+'.jws']=b'x';rows.append([record+'.jws','sha256='+'A'*43,'1'])
        elif problem=='extra_entry':rows.append(['missing.txt','sha256='+'A'*43,'1'])
        elif problem=='columns':rows[0].append('unexpected')
        elif problem=='padded_hash':rows[0][1]+='='
        out=io.StringIO();csv.writer(out,lineterminator='\n').writerows(rows);files[record]=out.getvalue().encode()
    mutate_zip(p,mutate)
    with pytest.raises(lr.ResourceError):op.wheel_info(p)


@pytest.mark.parametrize('version',['99.0','0.1','1','1.a','-1.0'])
def test_unsupported_wheel_version_refused(tmp_path,version):
    p=fake_wheel(tmp_path/'incoming')
    mutate_zip(p,lambda f:f.update({'alpha_demo-1.0.dist-info/WHEEL':f['alpha_demo-1.0.dist-info/WHEEL'].replace(b'1.0',version.encode())}),True)
    with pytest.raises(lr.ResourceError,match='WHEEL_VERSION'):op.wheel_info(p)


def test_newer_minor_explicit_warning(tmp_path):
    p=fake_wheel(tmp_path/'incoming')
    mutate_zip(p,lambda f:f.update({'alpha_demo-1.0.dist-info/WHEEL':f['alpha_demo-1.0.dist-info/WHEEL'].replace(b'1.0',b'1.1')}),True)
    assert op.wheel_info(p)['format_warnings']==['WHEEL_NEWER_MINOR']


def test_payload_crc_checked_not_only_metadata(tmp_path):
    p=fake_wheel(tmp_path/'incoming')
    with zipfile.ZipFile(p) as z:offset=z.getinfo('alpha_demo/__init__.py').header_offset
    raw=bytearray(p.read_bytes());n,e=struct.unpack_from('<HH',raw,offset+26);raw[offset+30+n+e]^=1;p.write_bytes(raw)
    with pytest.raises(lr.ResourceError):op.wheel_info(p)


def test_legacy_signature_exception_crc_checked(tmp_path):
    p=fake_wheel(tmp_path/'incoming')
    mutate_zip(p,lambda f:f.update({'alpha_demo-1.0.dist-info/RECORD.jws':b'legacy-opaque-signature'}))
    assert op.wheel_info(p)['record_checked']


@pytest.mark.parametrize('path',['alpha_demo//extra.txt','alpha_demo/./extra.txt','alpha_demo/extra.','alpha_demo/control\n.txt'])
def test_member_aliases_and_controls_rejected(tmp_path,path):
    p=fake_wheel(tmp_path/'incoming',extras={path:b'bad'})
    with pytest.raises(lr.ResourceError,match='WHEEL_PATH'):op.wheel_info(p)


def test_snapshot_replacement_rejected_before_venv(package_root,tmp_path,monkeypatch):
    first=bundle(tmp_path,package_root)
    wh2=tmp_path/'other';wh2.mkdir()
    for p in (first/'wheels').iterdir():shutil.copyfile(p,wh2/p.name)
    mutate_zip(wh2/'alpha_demo-1.0-py3-none-any.whl',lambda f:f.update({'alpha_demo/__init__.py':b'VALUE = 2\n'}),True)
    second=tmp_path/'second';op.seal(wh2,second,True,package_root)
    real=op.verify;swapped=[]
    def verify_then_swap(folder,root=op.ROOT):
        r=real(folder,root)
        if Path(folder)==first and not swapped:
            swapped.append(True)
            for p in second.rglob('*'):
                if p.is_file():shutil.copyfile(p,first/p.relative_to(second))
        return r
    monkeypatch.setattr(op,'verify',verify_then_swap)
    with pytest.raises(lr.ResourceError,match='BUNDLE_CHANGED'):op.install(first,True,package_root)
    assert not (package_root/'.venv').exists()


def test_manifest_only_reformat_is_still_a_new_snapshot(package_root,tmp_path,monkeypatch):
    first=bundle(tmp_path,package_root);real=op.verify;changed=[]
    def verify_then_change(folder,root=op.ROOT):
        r=real(folder,root)
        if Path(folder)==first and not changed:
            changed.append(True);p=first/'bundle.json';p.write_text(json.dumps(lr.json_read(p)))
        return r
    monkeypatch.setattr(op,'verify',verify_then_change)
    with pytest.raises(lr.ResourceError,match='BUNDLE_CHANGED'):op.install(first,True,package_root)
    assert not (package_root/'.venv').exists()


def test_real_offline_install_receipt_matches_verified_snapshot(package_root,tmp_path):
    b=bundle(tmp_path,package_root);verified=op.verify(b,package_root)
    result=op.install(b,True,package_root);assert result['ok']
    receipt=lr.json_read(package_root/'.local-resources/last-deps-install.json')
    assert receipt['snapshot']==verified['snapshot']
    python=package_root/'.venv'/('Scripts/python.exe' if sys.platform=='win32' else 'bin/python')
    proc=subprocess.run([str(python),'-c','import alpha_demo,beta_demo; print(alpha_demo.VALUE,beta_demo.VALUE)'],capture_output=True,text=True,timeout=20)
    assert proc.returncode==0 and proc.stdout.strip()=='1 1'


def test_declared_alias_must_really_belong_to_selected_face(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf','资源测试体');supply_inventory(monkeypatch,f)
    lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)
    path=local_root/'.local-resources/fonts.json';value=lr.json_read(path)
    value['bindings']['preview']['family_aliases'].append('不是内部名称')
    lr.save_json(path,value,replace=True)
    assert not lr.font_check(family='不是内部名称',sample='中文',root=local_root)['ok']
