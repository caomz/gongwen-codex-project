"""Resource integration regressions. Synthetic font files/wheels are temporary only."""
from __future__ import annotations
import copy
import base64
import csv
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import local_resources as lr
import offline_packages as op
import skill_adapter


def refresh(root):
    r=root/'resources';p=r/'catalog.json';cat=json.loads(p.read_bytes())
    cat['files']=[{'path':f.relative_to(r).as_posix(),'sha256':lr.sha(f.read_bytes())} for f in sorted(r.rglob('*')) if f.is_file() and f.name!='catalog.json']
    p.write_text(json.dumps(cat,ensure_ascii=False),encoding='utf-8')

@pytest.fixture
def local_root(tmp_path):
    root=tmp_path/'project';root.mkdir();shutil.copytree(ROOT/'resources',root/'resources')
    return root


def make_font(path, family='资源测试体',chars=None):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    chars=chars if chars is not None else '公文材料核对：标题正文，日期2026年11月26日；任务10项。中文ABC'
    cps=sorted({ord(c) for c in chars});names=['.notdef']+[f'u{c:06x}' for c in cps]
    fb=FontBuilder(1000,isTTF=True);fb.setupGlyphOrder(names);fb.setupCharacterMap({c:n for c,n in zip(cps,names[1:])})
    glyphs={}
    for n in names:
        pen=TTGlyphPen(None);pen.moveTo((50,0));pen.lineTo((500,700));pen.lineTo((850,0));pen.closePath();glyphs[n]=pen.glyph()
    fb.setupGlyf(glyphs);fb.setupHorizontalMetrics({n:(1000,0) for n in names})
    fb.setupHorizontalHeader(ascent=800,descent=-200)
    fb.setupNameTable({'familyName':family,'styleName':'Regular','uniqueFontIdentifier':'test-'+family,
                       'fullName':family,'psName':'ResourceTest-Regular','version':'Version 1.0'})
    fb.setupOS2(sTypoAscender=800,sTypoDescender=-200,usWinAscent=800,usWinDescent=200)
    fb.setupPost();fb.setupMaxp();fb.save(path);return path


def supply_inventory(monkeypatch,*files):
    rows=[]
    for f in files:
        rows.append({'path':str(f),'families':sorted({n for face in lr.inspect_font(f)['faces'] for n in face['family_names']})})
    monkeypatch.setattr(lr,'system_inventory',lambda:(rows,'synthetic inventory, not OS activation'))


def fake_wheel(folder,name='alpha_demo',version='1.0',requires=(),tag='py3-none-any',extras=None):
    folder.mkdir(parents=True,exist_ok=True);p=folder/f'{name}-{version}-{tag}.whl';di=f'{name}-{version}.dist-info'
    meta=f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\nRequires-Python: >=3.11\n'+''.join(f'Requires-Dist: {r}\n' for r in requires)+'\n'
    contents={f'{name}/__init__.py':b'VALUE = 1\n',di+'/METADATA':meta.encode(),di+'/WHEEL':f'Wheel-Version: 1.0\nGenerator: synthetic-resource-test\nRoot-Is-Purelib: true\nTag: {tag}\n'.encode(),di+'/RECORD':b'',di+'/licenses/LICENSE':b'Synthetic test package; no third-party code.\n'}
    contents.update(extras or {})
    # A valid positive fixture must have a complete RECORD. Mutation tests remain separate.
    record=io.StringIO();writer=csv.writer(record,lineterminator='\n')
    for name,raw in contents.items():
        if name==di+'/RECORD':continue
        writer.writerow([name,'sha256='+base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b'=').decode(),str(len(raw))])
    writer.writerow([di+'/RECORD','','']);contents[di+'/RECORD']=record.getvalue().encode()
    with zipfile.ZipFile(p,'w') as z:
        for k,v in contents.items():z.writestr(k,v)
    return p

@pytest.fixture
def package_root(local_root):
    p=local_root/'resources/dependencies/pins.json';o=json.loads(p.read_bytes());o['direct']={'alpha-demo':'1.0'};o['tested_environment_closure']={'alpha-demo':'1.0','beta-demo':'2.0'};p.write_text(json.dumps(o));refresh(local_root)
    return local_root


def bundle(tmp_path,root):
    wh=tmp_path/'incoming';fake_wheel(wh,requires=['beta-demo>=2']);fake_wheel(wh,'beta_demo','2.0')
    out=tmp_path/'bundle';op.seal(wh,out,True,root);return out


def rewrite_zip(path,changes=None,remove=()):
    with zipfile.ZipFile(path) as z:d={n:z.read(n) for n in z.namelist() if n not in remove}
    d.update(changes or {})
    with zipfile.ZipFile(path,'w') as z:
        for k,v in d.items():z.writestr(k,v)


def test_resources_catalog_is_clean():
    assert lr.catalog_check(ROOT)['ok']
    assert skill_adapter.check(ROOT)==[]
    assert len(list((ROOT/'.agents/skills').glob('*/SKILL.md')))==11


def test_original_font_observation_is_metadata_not_files():
    obj=lr.asset('fonts/attachment-inventory.json',ROOT)
    assert len(obj['observations'])==5
    assert sum(len(x['faces']) for x in obj['observations'])==6
    f=next(x for x in obj['observations'] if x['file']=='SIMFANG.TTF')
    assert '仿宋' in f['faces'][0]['family_names'] and '仿宋_GB2312' not in f['faces'][0]['family_names']
    assert all(not f['binary_included'] for f in obj['observations'])
    assert not any(p.suffix.lower() in lr.FONT_SUFFIXES for p in (ROOT/'resources').rglob('*'))


def test_ten_genres_are_reference_only_and_guarded():
    o=lr.asset('writing/genre-hints.json',ROOT)
    assert len(o['genres'])==10 and not o['authoritative_standard']
    assert all(not g['usable_for_beginner_delivery'] and len(g['guards'])>=4 for g in o['genres'])
    notice=next(g for g in o['genres'] if g['name']=='通知')
    assert '特此通知。' in notice['ending_examples']
    assert notice['opening_examples'][0]=='为{subject}，现{action}如下：'


def test_reference_general_preserves_qualifications():
    o=lr.asset('layout/general-reference.json',ROOT)
    assert o['general_page_mm']['bottom_derived']==35
    assert '一般' in o['clauses']['5.2.3'] and '绝对' in o['clauses']['5.2.3']
    assert o['mode']=='reference-only'


def test_resource_change_not_repaired(local_root):
    p=local_root/'resources/writing/elements.json';p.write_text('{}')
    assert not lr.catalog_check(local_root)['ok']
    with pytest.raises(lr.ResourceError,match='RESOURCE_CHANGED'):lr.asset('writing/elements.json',local_root)
    assert p.read_text()=='{}'


@pytest.mark.parametrize('name',['../secret','/absolute','a/../../secret','a\\secret'])
def test_catalog_paths_rejected(local_root,name):
    p=local_root/'resources/catalog.json';o=json.loads(p.read_bytes());o['files'][0]['path']=name;p.write_text(json.dumps(o))
    assert not lr.catalog_check(local_root)['ok']


def test_font_internal_name_and_readonly(tmp_path):
    f=make_font(tmp_path/'SIMFANG.TTF');before=f.read_bytes();r=lr.inspect_font(f,'中文ABC')
    assert r['faces'][0]['family_names']==['资源测试体']
    assert r['faces'][0]['sample_covered'] and r['read_only']
    assert f.read_bytes()==before and not r['font_installed'] and not r['license_verified']


def test_font_missing_glyph_no_source_text_echo(tmp_path):
    f=make_font(tmp_path/'t.ttf',chars='A');r=lr.inspect_font(f,'A非')
    assert r['faces'][0]['missing_codepoints']==['U+975E']
    assert '非' not in json.dumps(r,ensure_ascii=False)


def test_ttc_face_names_not_merged(tmp_path):
    from fontTools.ttLib import TTFont,TTCollection
    a=make_font(tmp_path/'a.ttf','字体甲');b=make_font(tmp_path/'b.ttf','字体乙')
    c=TTCollection();c.fonts=[TTFont(a),TTFont(b)];c.save(tmp_path/'set.ttc');c.close()
    r=lr.inspect_font(tmp_path/'set.ttc');assert [x['family_names'] for x in r['faces']]==[['字体甲'],['字体乙']]

@pytest.mark.parametrize('extension',['.woff','.txt','.zip'])
def test_font_unsupported_format(tmp_path,extension):
    f=tmp_path/('font'+extension);f.write_bytes(b'invalid')
    with pytest.raises(lr.ResourceError,match='FONT_FORMAT'):lr.inspect_font(f)


def test_broken_font_rejected(tmp_path):
    p=tmp_path/'broken.ttf';p.write_bytes(b'broken')
    with pytest.raises(lr.ResourceError,match='FONT_UNREADABLE'):lr.inspect_font(p)


def test_font_symlink_rejected(tmp_path):
    p=make_font(tmp_path/'a.ttf');l=tmp_path/'b.ttf';l.symlink_to(p)
    with pytest.raises(lr.ResourceError,match='RESOURCE_SYMLINK'):lr.inspect_font(l)

@pytest.mark.parametrize('sample',[None,'\x00',123,'x'*50001])
def test_invalid_sample_rejected(tmp_path,sample):
    p=make_font(tmp_path/'a.ttf')
    with pytest.raises(lr.ResourceError,match='FONT_SAMPLE'):lr.inspect_font(p,sample)


def test_binding_requires_real_operator_declaration(local_root,tmp_path):
    f=make_font(tmp_path/'a.ttf')
    with pytest.raises(lr.ResourceError,match='FONT_AUTHORIZATION'):lr.bind_font('preview',f,'资源测试体',root=local_root)
    assert not (local_root/'.local-resources').exists()

@pytest.mark.parametrize('family,index,code',[('仿宋',0,'FONT_FAMILY'),('资源测试体',-1,'FONT_FACE'),('资源测试体',3,'FONT_FACE')])
def test_binding_family_and_face_validation(local_root,tmp_path,family,index,code):
    f=make_font(tmp_path/'a.ttf')
    with pytest.raises(lr.ResourceError,match=code):lr.bind_font('preview',f,family,index,True,root=local_root)


def test_binding_without_glyph_coverage_refused(local_root,tmp_path):
    f=make_font(tmp_path/'a.ttf',chars='A')
    with pytest.raises(lr.ResourceError,match='FONT_GLYPHS'):lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)


def test_local_binding_is_not_system_activation(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf');supply_inventory(monkeypatch)
    r=lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)
    assert r['ok'] and not r['system_file_identified'] and not r['font_copied']
    assert not lr.font_check(root=local_root)['ok'] and lr.configured_preview_families(local_root)==[]
    assert list((local_root/'.local-resources').iterdir())==[local_root/'.local-resources/fonts.json']


def test_registered_matching_font_becomes_preview_choice(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf');supply_inventory(monkeypatch,f)
    lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)
    r=lr.font_check(root=local_root)
    assert r['ok'] and r['authorization_declared'] and not r['application_render_verified']
    assert lr.configured_preview_families(local_root)==['资源测试体']


def test_registered_changed_font_requires_new_review(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf');supply_inventory(monkeypatch,f)
    lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)
    f.write_bytes(f.read_bytes()+b'changed')
    r=lr.font_check(root=local_root)
    assert not r['ok'] and r['fonts']['preview']['reason']=='FONT_CHANGED'


def test_same_family_different_font_bytes_not_accepted(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf');b=tmp_path/'b.ttf';b.write_bytes(f.read_bytes()+b'different');supply_inventory(monkeypatch,b)
    lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)
    assert not lr.font_check(root=local_root)['ok']


def test_binding_no_implicit_overwrite(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf');supply_inventory(monkeypatch,f)
    lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)
    with pytest.raises(lr.ResourceError,match='FONT_BINDING_EXISTS'):lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)
    assert lr.bind_font('preview',f,'资源测试体',ack_license=True,replace=True,root=local_root)['ok']


def test_unbound_system_font_does_not_claim_authorization(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf');supply_inventory(monkeypatch,f)
    r=lr.font_check(family='资源测试体',root=local_root)
    assert r['ok'] and not r['authorization_declared'] and not r['full_compliance_certified']


def test_easy_uses_only_verified_configured_families(local_root,tmp_path,monkeypatch):
    from easy import core
    default=make_font(tmp_path/'default.ttf','Noto Sans CJK SC')
    custom=make_font(tmp_path/'custom.ttf','资源测试体')
    supply_inventory(monkeypatch,default,custom)
    lr.bind_font('preview',custom,'资源测试体',ack_license=True,root=local_root)
    monkeypatch.setattr(core,'ROOT',local_root)
    assert core.installed_preview_fonts()==['Noto Sans CJK SC','资源测试体']


def test_resource_references_in_relevant_skills():
    for name in ('gongwen-layout','gongwen-release','gongwen-intake','gongwen-draft','gongwen-genre','gongwen-review'):
        text=(ROOT/'.agents/skills'/name/'SKILL.md').read_text()
        assert '内置资源接入.md' in text
    assert (ROOT/'公文结果知识库/15_写作参考/维护者/字体与内置资源检查卡.md').exists()


def test_wheel_metadata_and_readonly(tmp_path):
    f=fake_wheel(tmp_path);before=f.read_bytes();r=op.wheel_info(f)
    assert r['name']=='alpha-demo' and r['version']=='1.0' and r['license_files']
    assert f.read_bytes()==before


def test_incompatible_wheel_rejected(tmp_path):
    f=fake_wheel(tmp_path,tag='cp27-cp27m-win32')
    with pytest.raises(lr.ResourceError,match='WHEEL_PLATFORM'):op.wheel_info(f)

@pytest.mark.parametrize('name,code',[('../bad.txt','WHEEL_PATH'),('/bad.txt','WHEEL_PATH'),('d/font.TTF','WHEEL_FONT'),('C:/bad','WHEEL_PATH')])
def test_wheel_unsafe_content_rejected(tmp_path,name,code):
    f=fake_wheel(tmp_path,extras={name:b'not-a-font'})
    with pytest.raises(lr.ResourceError,match=code):op.wheel_info(f)


def test_remote_dependency_refused(tmp_path):
    f=fake_wheel(tmp_path,requires=['beta-demo @ https://example.invalid/package.whl'])
    with pytest.raises(lr.ResourceError,match='WHEEL_REMOTE_DEP'):op.wheel_info(f)


def test_missing_wheel_metadata_rejected(tmp_path):
    f=fake_wheel(tmp_path);rewrite_zip(f,remove=('alpha_demo-1.0.dist-info/WHEEL',))
    with pytest.raises(lr.ResourceError,match='WHEEL_METADATA'):op.wheel_info(f)


def test_filename_metadata_mismatch_rejected(tmp_path):
    f=fake_wheel(tmp_path);rewrite_zip(f,{'alpha_demo-1.0.dist-info/METADATA':b'Metadata-Version: 2.1\nName: other\nVersion: 1.0\n'})
    with pytest.raises(lr.ResourceError,match='WHEEL_METADATA'):op.wheel_info(f)


def test_seal_requires_review(package_root,tmp_path):
    wh=tmp_path/'wh';fake_wheel(wh)
    with pytest.raises(lr.ResourceError,match='PACKAGE_REVIEW_REQUIRED'):op.seal(wh,tmp_path/'out',root=package_root)
    assert not (tmp_path/'out').exists()


def test_seal_verify_complete_closure(package_root,tmp_path):
    b=bundle(tmp_path,package_root);r=op.verify(b,package_root)
    assert r['ok'] and r['wheels']==2 and not r['network_used'] and not r['publisher_authenticated']
    text=(b/'requirements.lock').read_text();assert text.count('--hash=sha256:')==2 and ' @ ' not in text


def test_missing_transitive_dependency_refused(package_root,tmp_path):
    wh=tmp_path/'wh';fake_wheel(wh,requires=['beta-demo>=2'])
    with pytest.raises(lr.ResourceError,match='WHEEL_DEPENDENCY'):op.seal(wh,tmp_path/'out',True,package_root)
    assert not (tmp_path/'out').exists()


def test_wrong_direct_version_refused(package_root,tmp_path):
    wh=tmp_path/'wh';fake_wheel(wh,version='1.1')
    with pytest.raises(lr.ResourceError,match='WHEEL_DIRECT_PIN'):op.seal(wh,tmp_path/'out',True,package_root)


def test_wrong_tested_transitive_version_refused(package_root,tmp_path):
    wh=tmp_path/'wh';fake_wheel(wh,requires=['beta-demo>=2']);fake_wheel(wh,'beta_demo','3.0')
    with pytest.raises(lr.ResourceError,match='WHEEL_TESTED_PIN'):op.seal(wh,tmp_path/'out',True,package_root)


def test_unneeded_package_not_silently_installed(package_root,tmp_path):
    wh=tmp_path/'wh';fake_wheel(wh);fake_wheel(wh,'unrelated_demo','1.0')
    with pytest.raises(lr.ResourceError,match='WHEEL_UNSELECTED'):op.seal(wh,tmp_path/'out',True,package_root)


def test_existing_output_preserved(package_root,tmp_path):
    wh=tmp_path/'wh';fake_wheel(wh);out=tmp_path/'out';out.mkdir();(out/'keep').write_text('keep')
    with pytest.raises(lr.ResourceError,match='RESOURCE_EXISTS'):op.seal(wh,out,True,package_root)
    assert (out/'keep').read_text()=='keep'


def test_package_tampering_rejected(package_root,tmp_path):
    b=bundle(tmp_path,package_root);f=next((b/'wheels').glob('*'));f.write_bytes(f.read_bytes()+b'changed')
    with pytest.raises(lr.ResourceError,match='BUNDLE_CHANGED'):op.verify(b,package_root)


def test_lock_tampering_even_with_updated_hash_refused(package_root,tmp_path):
    b=bundle(tmp_path,package_root);p=b/'requirements.lock';p.write_text('evil @ https://example.invalid/evil.whl')
    m=json.loads((b/'bundle.json').read_bytes());m['requirements_sha256']=lr.sha(p.read_bytes());(b/'bundle.json').write_text(json.dumps(m))
    with pytest.raises(lr.ResourceError,match='BUNDLE_LOCK'):op.verify(b,package_root)


def test_bundle_extra_file_refused(package_root,tmp_path):
    b=bundle(tmp_path,package_root);(b/'install.sh').write_text('echo unexpected')
    with pytest.raises(lr.ResourceError,match='BUNDLE_EXTRA'):op.verify(b,package_root)


def test_bundle_platform_change_refused(package_root,tmp_path):
    b=bundle(tmp_path,package_root);p=b/'bundle.json';m=json.loads(p.read_bytes());m['target']['machine']='other';p.write_text(json.dumps(m))
    with pytest.raises(lr.ResourceError,match='BUNDLE_TARGET'):op.verify(b,package_root)


def test_download_plan_never_calls_pip(package_root,tmp_path,monkeypatch):
    monkeypatch.setattr(op.subprocess,'run',lambda *a,**k:pytest.fail('must not run'))
    r=op.download_plan(tmp_path/'new',package_root)
    assert not r['executed'] and r['may_use_network_when_run'] and '--only-binary=:all:' in r['command']
    assert not (tmp_path/'new').exists()


def test_install_requires_confirmation(package_root,tmp_path):
    b=bundle(tmp_path,package_root)
    with pytest.raises(lr.ResourceError,match='INSTALL_CONFIRM_REQUIRED'):op.install(b,root=package_root)
    assert not (package_root/'.venv').exists()


def test_install_does_not_replace_existing_venv(package_root,tmp_path):
    b=bundle(tmp_path,package_root);(package_root/'.venv').mkdir()
    with pytest.raises(lr.ResourceError,match='VENV_EXISTS'):op.install(b,True,package_root)


def test_installer_is_explicit_isolated_hashed_binary_offline(package_root,tmp_path,monkeypatch):
    b=bundle(tmp_path,package_root);calls=[]
    monkeypatch.setattr(op.venv,'EnvBuilder',lambda **kw:SimpleNamespace(create=lambda dest:None))
    def run(cmd,**kw):calls.append((cmd,kw));return SimpleNamespace(returncode=0,stdout='synthetic installation only')
    monkeypatch.setattr(op.subprocess,'run',run)
    r=op.install(b,True,package_root);cmd,kw=calls[0]
    for flag in ('--isolated','--no-index','--require-hashes','--only-binary=:all:','--no-cache-dir'):assert flag in cmd
    assert not kw.get('shell',False) and kw['cwd']==package_root and r['ok'] and not r['fonts_installed']

@pytest.mark.parametrize('args',[['list'],['check'],['elements'],['genre','报告'],['layout'],['--help'],['deps-plan','--wheelhouse','runs/test-wheels']])
def test_resource_cli_from_other_cwd(tmp_path,args):
    r=subprocess.run([sys.executable,str(ROOT/'project.py'),'resources',*args],cwd=tmp_path,capture_output=True,text=True,timeout=40)
    assert r.returncode==0 and 'Traceback' not in r.stderr


def test_unknown_genre_is_structured_error(tmp_path):
    r=subprocess.run([sys.executable,str(ROOT/'project.py'),'resources','genre','does-not-exist'],cwd=tmp_path,capture_output=True,text=True)
    assert r.returncode==2 and json.loads(r.stdout)['code']=='GENRE_UNKNOWN' and 'Traceback' not in r.stderr


def test_resource_check_and_plan_have_no_local_writes():
    assert not (ROOT/'.local-resources').exists()
    assert lr.catalog_check(ROOT)['ok']
    op.download_plan(ROOT/'runs/not-created')
    assert not (ROOT/'.local-resources').exists()


def test_catalog_non_object_entry_does_not_crash(local_root):
    p=local_root/'resources/catalog.json';o=json.loads(p.read_bytes());o['files'].append('bad');p.write_text(json.dumps(o))
    r=lr.catalog_check(local_root)
    assert not r['ok'] and {'code':'RESOURCE_RECORD_INVALID'} in r['issues']


def test_duplicate_json_keys_fail_without_echo(tmp_path):
    p=tmp_path/'bad.json';p.write_text('{"private": "secret", "private": "other"}')
    with pytest.raises(lr.ResourceError) as e:lr.json_read(p)
    assert e.value.code=='RESOURCE_JSON' and 'secret' not in e.value.hint


def test_resource_files_are_selected_but_local_fonts_are_not_staged():
    import test_workspace
    paths=test_workspace.selected_paths(ROOT)
    assert 'resources/fonts/profiles.json' in paths
    assert not any('.local-resources' in p or Path(p).suffix.lower() in lr.FONT_SUFFIXES for p in paths)


def test_all_runtime_dependency_pins_preserve_baseline():
    p=lr.asset('dependencies/pins.json',ROOT)
    import project_checks
    assert p['direct']==project_checks.PINS


def test_font_bind_never_invokes_system_installer(local_root,tmp_path,monkeypatch):
    f=make_font(tmp_path/'a.ttf');supply_inventory(monkeypatch,f)
    monkeypatch.setattr(lr.subprocess,'run',lambda *a,**k:pytest.fail('font-binding must not execute installer'))
    assert lr.bind_font('preview',f,'资源测试体',ack_license=True,root=local_root)['ok']
    assert not any(p.suffix.lower() in lr.FONT_SUFFIXES for p in local_root.rglob('*'))


def test_bundle_wheel_symlink_refused(package_root,tmp_path):
    b=bundle(tmp_path,package_root);p=next((b/'wheels').glob('*'));other=tmp_path/'external.whl';p.rename(other);p.symlink_to(other)
    with pytest.raises(lr.ResourceError,match='RESOURCE_SYMLINK'):op.verify(b,package_root)


def test_forged_bundle_authentication_claim_refused(package_root,tmp_path):
    b=bundle(tmp_path,package_root);p=b/'bundle.json';m=json.loads(p.read_bytes());m['source_authenticity_verified']=True;p.write_text(json.dumps(m))
    with pytest.raises(lr.ResourceError,match='BUNDLE_CLAIM'):op.verify(b,package_root)


def test_source_distribution_rejected_before_execution(tmp_path):
    p=tmp_path/'alpha-1.0.tar.gz';p.write_bytes(b'never execute')
    with pytest.raises(lr.ResourceError,match='WHEEL_ONLY'):op.wheel_info(p)


def test_evolution_freezes_only_public_resources_not_local_fonts():
    import skill_evolution as evolution
    raw=(ROOT/'.agents/skills/gongwen-draft/SKILL.md').read_bytes()
    files=evolution.ref_files(ROOT,'gongwen-draft',raw)
    assert 'resources/writing/genre-hints.json' in files
    assert 'resources/fonts/profiles.json' in files
    assert 'reviewed_public_resources' in evolution.estimate(ROOT,'gongwen-draft')['inventory']['baseline']['byte_scope']
    assert not any('.local-resources' in p or '20_简易任务' in p or p.endswith('.ttf') for p in files)

@pytest.mark.parametrize('rel',['.local-resources/fonts.json','resources/fonts/private.ttf','resources/unreviewed.md','公文结果知识库/07_任务/private.md'])
def test_evolution_rejects_unregistered_private_resource_scope(rel):
    import skill_evolution as evolution
    raw=f'---\nname: gongwen-draft\ndescription: synthetic\n---\n[x](../../../{rel})'.encode()
    with pytest.raises(evolution.GateError,match='REFERENCE_SCOPE'):
        evolution.ref_files(ROOT,'gongwen-draft',raw)


def test_maintainer_note_does_not_expand_beginner_seven_card_set():
    assert len(list((ROOT/'公文结果知识库/15_写作参考').glob('*.md')))==7
    assert (ROOT/'公文结果知识库/15_写作参考/维护者/字体与内置资源检查卡.md').exists()
