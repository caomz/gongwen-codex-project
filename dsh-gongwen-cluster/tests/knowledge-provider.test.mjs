import test from 'node:test';
import assert from 'node:assert/strict';
import { createProvider } from '../src/provider.mjs';

test('each skill includes the bundled knowledge contract without auto-reading a vault',async()=>{
  const provider=createProvider();
  for(const item of await provider.list()) {
    const loaded=await provider.get(item);
    assert.match(loaded.content,/Obsidian 配套交接契约 1\.1/);
    assert.match(loaded.content,/knowledge\.py prepare/);
    assert.match(loaded.content,/仅当用户明确指定/);
    assert.equal(loaded.metadata.clusterVersion,'0.2.0-alpha.2');
    assert.equal(loaded.metadata.companionVersion,'0.1.1');
  }
});
