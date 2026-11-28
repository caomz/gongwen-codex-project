import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, readFile, mkdir, symlink, rm } from 'node:fs/promises';
import { join, dirname } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { createProvider, apply, safeRead, inject } from '../src/provider.mjs';
const ROOT = fileURLToPath(new URL('../', import.meta.url));
const hash = x => createHash('sha256').update(x).digest('hex');

test('lists ten unique role summaries without loading bodies', async () => {
  const candidates = await createProvider().list();
  assert.equal(candidates.length, 10);
  assert.equal(new Set(candidates.map(c=>c.name)).size, 10);
  for (const item of candidates) {
    assert.equal(item.provider, 'gongwen-cluster');
    assert.equal(item.rank, 600);
    assert.equal(item.resourceBase.kind, 'directory');
    assert.equal('content' in item, false);
    assert.deepEqual(item.invocation, {modelInvocable:true,userInvocable:true});
  }
});
test('every packaged skill loads with correct resource base', async () => {
  const p=createProvider();
  for(const c of await p.list()) {
    const d=await p.get(c);
    assert.equal(d.name,c.name);assert.match(d.content,/共同约束/);
    assert.equal(d.content.startsWith('---'),false);
    assert.equal(d.resourceBase.path,dirname(d.path));
    assert.match(d.content,/集群包根目录/);
  }
});
test('enabledSkills selects only named roles', async()=>{
  const p=createProvider({enabledSkills:['gongwen-layout','gongwen-docx-audit']});
  assert.equal((await p.list()).length,2);
});
test('unknown roles fail instead of silently disappearing',async()=>{
  await assert.rejects(createProvider({enabledSkills:['not-a-role']}).list(),/Unknown enabled/);
});
for(const config of [null,[],{enabledSkills:'x'},{enabledSkills:['gongwen-layout','gongwen-layout']},{enabledSkills:['../x']},{unknown:true},{upstreamLockfile:'relative.json'}]) {
  test(`reject invalid config ${JSON.stringify(config)}`,()=>assert.throws(()=>createProvider(config)));
}
test('a candidate cannot make provider read an arbitrary path',async()=>{
  assert.equal(await createProvider().get({name:'gongwen-layout',locator:'../../secret'}),undefined);
});
test('respects caller and lifecycle aborts',async()=>{
  const controller=new AbortController();controller.abort(new Error('cancelled'));
  await assert.rejects(createProvider().list({signal:controller.signal}),/cancelled/);
  await assert.rejects(createProvider({}, {signal:controller.signal}).list(),/cancelled/);
});
test('apply delegates provider lifetime to registry',()=>{
  assert.deepEqual(inject,['skills']);let provider;
  const disposer=()=>{};
  const returned=apply({skills:{registerProvider(factory){provider=factory({});return disposer;}}});
  assert.equal(provider.name,'gongwen-cluster');assert.equal(returned,disposer);
});
test('missing DSH registry fails visibly',()=>assert.throws(()=>apply({}),/skills service/));
test('file reads reject traversal and hash mismatch',async()=>{
  await assert.rejects(safeRead(ROOT,'../secret'),/traversal/);
  await assert.rejects(safeRead(ROOT,'/etc/passwd'),/traversal/);
  await assert.rejects(safeRead(ROOT,'package.json','0'.repeat(64)),/SHA256/);
});
test('file reads reject symlink escape',async()=>{
  const temp=await mkdtemp(join(tmpdir(),'gw-escape-'));
  try {await mkdir(join(temp,'inside'));await writeFile(join(temp,'outside'),'secret');
    await symlink(join(temp,'outside'),join(temp,'inside','link'));
    await assert.rejects(safeRead(join(temp,'inside'),'link'),/escapes/);
  }finally{await rm(temp,{recursive:true,force:true});}
});
test('reviewed upstream references bind lazily and fail on later tampering',async()=>{
  const temp=await mkdtemp(join(tmpdir(),'gw-bind-'));
  try {
    const text='---\nname: example\ndescription: example\n---\nReference only.';
    const lic='MIT test fixture';await writeFile(join(temp,'SKILL.md'),text);await writeFile(join(temp,'LICENSE'),lic);
    const binding={source_id:'liuxiangjian',role:'gongwen-style',root:temp,entry:'SKILL.md',sha256:hash(text),
      license_file:'LICENSE',license_sha256:hash(lic),commit:'a'.repeat(40),reviewed:true,license_approved:true,integration_mode:'reference-only'};
    const lock=join(temp,'upstreams.json');await writeFile(lock,JSON.stringify({schema_version:'1.0',bindings:[binding]}));
    const provider=createProvider({upstreamLockfile:lock});const c=(await provider.list()).find(x=>x.name==='gongwen-style');
    assert.match((await provider.get(c)).content,/经本机显式确认的上游参考/);
    await writeFile(join(temp,'SKILL.md'),'changed');await assert.rejects(provider.get(c),/SHA256/);
  }finally{await rm(temp,{recursive:true,force:true});}
});
test('unreviewed and ambiguous-license sources remain blocked',async()=>{
  const temp=await mkdtemp(join(tmpdir(),'gw-denied-'));
  try {
    const lock=join(temp,'lock.json');
    await writeFile(lock,JSON.stringify({schema_version:'1.0',bindings:[{source_id:'cycleuser',role:'gongwen-genre'}]}));
    const provider=createProvider({upstreamLockfile:lock});
    const c=(await provider.list()).find(x=>x.name==='gongwen-genre');
    await assert.rejects(provider.get(c),/license scope/);
    await writeFile(lock,JSON.stringify({schema_version:'1.0',bindings:[{source_id:'dyz',role:'gongwen-genre'}]}));
    await assert.rejects(provider.get(c),/requires explicit review/);
  }finally{await rm(temp,{recursive:true,force:true});}
});
test('package is a prebuilt bundle with no install hooks',async()=>{
  const pkg=JSON.parse(await readFile(join(ROOT,'package.json'),'utf8'));
  assert.equal(pkg.dsh.bundle.patch,'./cordis.patch.yml');
  for(const hook of ['install','postinstall','preinstall','prepare']) assert.equal(pkg.scripts[hook],undefined);
  assert.equal(pkg.dependencies,undefined);
});
