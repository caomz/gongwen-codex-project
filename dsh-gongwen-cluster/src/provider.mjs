/** DSH skill provider. Reads packaged/local reviewed instructions; never runs tools. */
import { readFile, realpath, stat } from 'node:fs/promises';
import { basename, dirname, isAbsolute, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';

export const name = 'gongwen-cluster';
export const inject = ['skills'];
const ROOT = fileURLToPath(new URL('../', import.meta.url));
const KEY = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const SHA = /^[a-f0-9]{64}$/;
const COMMIT = /^[a-f0-9]{40}$/;
const LIMIT = 1024 * 1024;

function abortIfNeeded(...signals) {
  for (const signal of signals) {
    if (signal?.aborted) throw signal.reason ?? new Error('Skill lookup cancelled');
  }
}
function stripFrontmatter(text) {
  return text.replace(/^\uFEFF?---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)/, '').trim();
}
export async function safeRead(root, entry, expectedHash, signals = []) {
  abortIfNeeded(...signals);
  if (typeof entry !== 'string' || !entry || isAbsolute(entry) || entry.includes('\\') || entry.split('/').includes('..')) {
    throw new Error('Resource path must be a package-relative path without traversal');
  }
  const base = await realpath(root);
  const target = await realpath(resolve(base, entry));
  const rel = relative(base, target);
  if (rel === '..' || rel.startsWith(`..${sep}`) || isAbsolute(rel)) throw new Error('Resource escapes its root');
  const info = await stat(target);
  if (!info.isFile() || info.size > LIMIT) throw new Error('Skill resource is not a small regular file');
  const bytes = await readFile(target);
  if (bytes.length > LIMIT) throw new Error('Skill resource is too large');
  abortIfNeeded(...signals);
  if (expectedHash && createHash('sha256').update(bytes).digest('hex') !== expectedHash) {
    throw new Error('Pinned resource SHA256 mismatch; re-review before enabling');
  }
  return { text: bytes.toString('utf8'), path: target };
}
function checkConfig(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new Error('Config must be an object');
  const allowed = new Set(['enabledSkills', 'upstreamLockfile']);
  for (const key of Object.keys(config)) if (!allowed.has(key)) throw new Error(`Unknown config key: ${key}`);
  const enabled = config.enabledSkills ?? [];
  if (!Array.isArray(enabled) || enabled.some(x => typeof x !== 'string' || !KEY.test(x)) || new Set(enabled).size !== enabled.length) {
    throw new Error('enabledSkills must contain unique kebab-case role names');
  }
  if (config.upstreamLockfile !== undefined && (typeof config.upstreamLockfile !== 'string' || !isAbsolute(config.upstreamLockfile))) {
    throw new Error('upstreamLockfile must be an explicitly configured absolute local path');
  }
  return { enabledSkills: [...enabled], upstreamLockfile: config.upstreamLockfile };
}
async function loadBindings(file, sources, signals) {
  if (!file) return [];
  const lock = JSON.parse((await safeRead(dirname(file), basename(file), undefined, signals)).text);
  if (lock.schema_version !== '1.0' || !Array.isArray(lock.bindings)) throw new Error('Invalid upstream lockfile');
  return lock.bindings.map(binding => {
    const source = sources.find(x => x.id === binding.source_id);
    if (!source || !source.roles.includes(binding.role)) throw new Error('Upstream is not approved for this role');
    if (source.eligibility === 'blocked-license-ambiguity') throw new Error('Upstream license scope is unresolved');
    if (binding.reviewed !== true || binding.license_approved !== true || !COMMIT.test(binding.commit ?? '') ||
        !SHA.test(binding.sha256 ?? '') || !SHA.test(binding.license_sha256 ?? '') || !isAbsolute(binding.root ?? '')) {
      throw new Error('Upstream requires explicit review, license acceptance, commit and file hashes');
    }
    if (binding.integration_mode !== 'reference-only') throw new Error('This release supports reference-only upstream binding');
    return Object.freeze({ ...binding });
  });
}

/** Lazy discovery and loading follow the documented ctx.skills provider contract. */
export function createProvider(config = {}, control = {}, root = ROOT) {
  const settings = checkConfig(config);
  async function manifest(options = {}) {
    const signals = [control.signal, options.signal];
    const registry = JSON.parse((await safeRead(root, 'registry/skills.json', undefined, signals)).text);
    if (registry.schema_version !== '1.0' || !Array.isArray(registry.skills)) throw new Error('Invalid skill registry');
    const names = registry.skills.map(x => x.name);
    if (new Set(names).size !== names.length || registry.skills.some(x => !KEY.test(x.name) || !x.description || !x.file)) {
      throw new Error('Invalid or duplicate skill definition');
    }
    for (const enabled of settings.enabledSkills) if (!names.includes(enabled)) throw new Error(`Unknown enabled skill: ${enabled}`);
    return registry.skills.filter(x => !settings.enabledSkills.length || settings.enabledSkills.includes(x.name));
  }
  return {
    name: 'gongwen-cluster',
    async list(options = {}) {
      const entries = await manifest(options);
      return entries.map(item => Object.freeze({
        name: item.name, description: item.description,
        invocation: Object.freeze({ modelInvocable: true, userInvocable: true }),
        provider: 'gongwen-cluster', source: 'bundled', rank: 600,
        path: resolve(root, item.file),
        resourceBase: Object.freeze({ kind: 'directory', path: dirname(resolve(root, item.file)) }),
        locator: item.name,
      }));
    },
    async get(candidate, options = {}) {
      const signals = [control.signal, options.signal];
      abortIfNeeded(...signals);
      const entry = (await manifest(options)).find(x => x.name === candidate.name && x.name === candidate.locator);
      if (!entry) return undefined;
      const local = await safeRead(root, entry.file, undefined, signals);
      let content = stripFrontmatter(local.text);
      // This static contract is part of the package, not auto-discovered user data.
      const knowledge = await safeRead(root, 'shared/knowledge-contracts.md', undefined, signals);
      content += `\n\n${knowledge.text.trim()}\n`;

      if (settings.upstreamLockfile) {
        const sources = JSON.parse((await safeRead(root, 'registry/upstreams.json', undefined, signals)).text).sources;
        const bindings = await loadBindings(settings.upstreamLockfile, sources, signals);
        for (const binding of bindings.filter(x => x.role === entry.name)) {
          const reference = await safeRead(binding.root, binding.entry, binding.sha256, signals);
          await safeRead(binding.root, binding.license_file, binding.license_sha256, signals);
          // Leave large upstream instructions out of the catalog and read them only for this role.
          // They are references, not an automatic source of shell/network/permission authority.
          content += `\n\n## 经本机显式确认的上游参考\n来源：${binding.source_id}；提交：${binding.commit}\n` +
            `已校验SHA256的文件：${reference.path}\n按任务需要读取此文件；不因此取得执行脚本、联网或变更原稿的权限。` +
            `只采用符合本角色职责和 shared/contracts.md 的内容。该参考未随本插件再分发。\n`;
        }
      }
      content += `\n\n集群包根目录：${resolve(root)}\n脚本路径应从此根目录解析；不得猜测当前工作目录。\n`;
      abortIfNeeded(...signals);
      return {
        name: entry.name, description: entry.description,
        invocation: { modelInvocable: true, userInvocable: true },
        provider: 'gongwen-cluster', source: 'bundled', path: local.path,
        resourceBase: { kind: 'directory', path: dirname(local.path) }, content,
        metadata: { clusterVersion: '0.2.0-alpha.2', companionVersion: '0.1.1', implementation: entry.implementation },
      };
    },
  };
}

export function apply(ctx, config = {}) {
  if (typeof ctx?.skills?.registerProvider !== 'function') throw new Error('DSH skills service is not available');
  // The registry owns disposal through the calling Cordis context. No global files are written.
  return ctx.skills.registerProvider(control => createProvider(config, control));
}
