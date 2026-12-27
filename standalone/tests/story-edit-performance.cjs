'use strict';
// Regression guards for the story-editing hot paths: the saved signature must not walk the
// 50k-entry ownership map, text edits must not rebuild the whole list, and link-neutral
// mutations must not enumerate or renumber the whole mod.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const I = require('../indexed-talks.js');
const { app } = require('./app-parts.cjs');
const clone = v => I.clone(v);
const context = extra => {
  const box = { console, IndexedTalks: I, clone, ...extra };
  vm.createContext(box);
  return box;
};

// 1. The signature keeps the ownership map out of the serialized document and uses plain
// JSON for the 50k order array. Changing only owners must not change the signature.
{
  const box = context({ S: null });
  vm.runInContext(app('signatureFromParts','currentSignature','pinnedSnapshot'), box);
  const S = {
    doc: { talks: { 1: { id: 1 } }, events: {}, options: {}, talkOwners: { 1: { marker: 'OWNERS_MARKER' } } },
    order: [1], deleted: [], replacements: {}, premises: {}, branchFolders: {},
    pinned: { talks: new Set(), options: new Set(), events: new Set() },
  };
  box.S = S;
  const signature = box.currentSignature();
  assert(!signature.includes('OWNERS_MARKER'), 'talkOwners leaked into the signature');
  const parts = I.parse(signature);
  assert.equal(parts.length, 7);
  assert.equal(parts[0].talkOwners, undefined);
  assert.deepEqual(parts[1], [1]);
  S.doc.talkOwners = { 1: { marker: 'CHANGED' } };
  assert.equal(box.currentSignature(), signature, 'owner-only change changed the signature');
}

// 2. Seeding the ownership snapshot must reuse the live map as the base; repeated snapshots
// with the same map must not enumerate it, while a changed map still produces a correct delta.
{
  const box = context({});
  vm.runInContext(app('snapshotBases','sameValue','plainValue','rebase','objectDelta','objectRestore','seedOwnershipSnapshot','ownershipSnapshotDelta'), box);
  const owners = { 1: [1], 2: [1] };
  box.seedOwnershipSnapshot(owners);
  assert.equal(box.ownershipSnapshotDelta(owners), box.ownershipSnapshotDelta(owners));
  const guarded = new Proxy(owners, { ownKeys() { throw Error('owners scanned'); } });
  box.seedOwnershipSnapshot(guarded);
  assert.doesNotThrow(() => box.ownershipSnapshotDelta(guarded));
  const seeded = { 1: [1], 2: [1] };
  box.seedOwnershipSnapshot(seeded);
  const delta = box.ownershipSnapshotDelta({ 1: [1], 2: [1, 2] });
  assert.deepEqual(box.objectRestore(delta), { 1: [1], 2: [1, 2] });
}

// 3. A changed option text updates the title of its folder in place; the list is not rebuilt.
{
  const title = { innerHTML: '' };
  const node = { dataset: { folder: '1:101' }, querySelector: () => title };
  const box = context({
    S: { branchFolders: { '1:101': { optionId: 101 } } },
    document: { querySelectorAll: () => [node] },
    StudentAgeRecordLabels: { html: (id, value) => `[${id}] ${value}` },
    renderList() { throw Error('option typing must not rebuild the talk list'); },
  });
  vm.runInContext(app('updateOptionTextCard'), box);
  box.updateOptionTextCard(101, '新选项');
  assert.equal(title.innerHTML, '[101] 新选项');
}

// 4. The display-name field is a text edit, not a structural mutation: no ownership sync,
// no renumber scheduling, no full render.
{
  const row = { id: 1, roleName: '' };
  let mutates = 0, histories = 0, dirty = 0, cards = 0, previews = 0;
  const box = context({
    S: { doc: { talks: { 1: row } } }, editable: () => true, talk: () => row,
    history: () => histories++, updateTextDirty: () => dirty++,
    updateTalkTextCard: () => cards++, updatePreviewText: () => previews++,
    mutate: () => { mutates++; },
  });
  vm.runInContext(app('setSpeakerName'), box);
  box.setSpeakerName(' 测试名字 ');
  assert.equal(row.roleName, '测试名字');
  assert.equal(mutates, 0, 'display name must not enter the structural mutation pipeline');
  assert.deepEqual([histories, dirty, cards, previews], [1, 1, 1, 1]);
}

// 5. A link-neutral mutation must not build a whole-table Set, recompute ownership, or
// schedule auto-renumbering. A link change still performs both.
{
  let version = 1, syncs = 0, external = 0, renumbers = 0, anchors = null;
  // The log of the table tells which lines are new; the directory of all lines is never copied.
  const added = [], info = { get linkVersion() { return version; }, linkLog: [], born: () => added.splice(0), keys() { throw Error('line directory copied for one edit'); } };
  const talks = new Proxy({}, { ownKeys() { throw Error('whole table enumerated'); } });
  const S = { doc: { talks, options: { 101: { id: 101 } }, events: { 1: { id: 1 } }, talkOwners: {} }, event: 1, selected: 1 };
  const box = context({
    S, Remote: { info: () => info }, editable: () => true, history: () => {},
    premiseHolders: () => new Set(), talk: () => null,
    syncOwnership: before => { syncs++; anchors = before; }, syncExternal: () => external++, carryMusic() {},
    cleanLostPremises() {}, reconcileStoryClaims() {}, updateDirty: () => {},
    render: () => {}, scheduleRenumber: () => renumbers++,
    linkStamp: () => version, currentEndings: () => [], carryEndings() {},
  });
  vm.runInContext(app('freshLines', 'mutate'), box);
  box.mutate('text', () => {});
  assert.equal(renumbers, 0, 'text edit scheduled renumbering');
  assert.equal(syncs, 1);
  assert.equal(anchors, null);
  box.mutate('link', () => { version = 2; });
  assert.equal(renumbers, 1, 'link edit did not schedule renumbering');
  assert.equal(syncs, 2);
  box.mutate('add', () => { info.linkLog.push(['3', false]); added.push('3'); version = 3; });
  assert.equal(renumbers, 2);
  assert.deepEqual([Array.from(anchors.fresh), anchors.has('3'), anchors.has('2')], [['3'], false, true]);
}

// 6. Option parent counts are reused while the talk link version is unchanged.
{
  let calls = 0, version = 1;
  const Branches = { optionParentCounts: () => { calls++; return new Map(); } };
  const Remote = { info: () => ({ linkVersion: version }) };
  const box = context({ Branches, Remote });
  vm.runInContext(app('optionCountsCache','optionParentCountsFor'), box);
  const doc = { talks: {} };
  box.optionParentCountsFor(doc);
  box.optionParentCountsFor(doc);
  assert.equal(calls, 1);
  version = 2;
  box.optionParentCountsFor(doc);
  assert.equal(calls, 2);
  box.optionParentCountsFor({ talks: {} });
  assert.equal(calls, 3);
}

// 7. A save holds only what changed: rows with the state they were edited from, and for the
// ownership map only the entries that differ. An unchanged map is not sent at all.
{
  const owners = { 1: [1], 2: [1] };
  const saved = { doc: { talks: { 1: { id: 1, content: '旧' }, 2: { id: 2 } }, events: {}, options: {}, talkOwners: owners }, order: [1, 2], deleted: [], replacements: {}, premises: {}, branchFolders: {}, pinned: { talks: [], options: [], events: [] } };
  const now = { ...clone(saved), pinned: { talks: new Set(), options: new Set(), events: new Set() }, idMappings: {} };
  now.doc.talkOwners = owners;
  const box = context({ MAPS: ['talks', 'events', 'options'], ids: v => (Array.isArray(v) ? v.map(Number) : []) });
  vm.runInContext(app('STORY_TABLES', 'sameValue', 'plainFolders', 'hasMapping', 'rowDelta', 'byId', 'storyDiff', 'emptyPatch'), box);
  const plain = v => JSON.parse(JSON.stringify(v));
  const emptyPatch = vm.runInContext('emptyPatch', box);
  assert.equal(emptyPatch(box.storyDiff(now, saved)), true);
  now.doc.talks[1].content = '新';
  assert.deepEqual(plain(box.storyDiff(now, saved)), { rows: { talks: { set: { 1: { id: 1, content: '新' } }, remove: [], base: { 1: { id: 1, content: '旧' } } } }, maps: {}, values: {} });
  now.doc.talkOwners = { ...owners, 2: [1, 7] };
  assert.deepEqual(plain(box.storyDiff(now, saved).maps), { talkOwners: { set: { 2: [1, 7] }, remove: [] } });
}

// 8. Dirty checking must not walk the 50k ownership map while the live and saved maps
// are the same object (the normal state after loading a project).
{
  const owners = new Proxy({ 1: [1] }, { ownKeys() { throw Error('owners scanned'); } });
  const box = context({ S: { doc: { talkOwners: owners }, savedOwners: owners } });
  vm.runInContext(app('sameValue', 'ownersDiffer'), box);
  assert.equal(box.ownersDiffer(), false);
}

// 9. Selecting a line that is already in the rendered list updates that card and the
// editor/preview only; rebuilding the 100-card list was the selection long task.
{
  const selectedCard = { classList: { add() {}, remove() {} }, setAttribute() {} };
  const folder = { dataset: { folder: '1:101' }, classList: { add() {}, remove() {} } };
  let lists = 0, editors = 0, previews = 0, selections = 0, scrolls = 0;
  const document = {
    querySelector: selector => selector.includes('.talk-card[data-id=') ? selectedCard : null,
    querySelectorAll: selector => selector.includes('.branch-folder') ? [folder] : [],
  };
  const box = context({
    S: { selected: 1, activeFolder: '1:101' }, document, showSelectedTalk() {},
    renderChrome() {}, renderEditor: () => editors++, renderPreview: () => previews++,
    storySelection: { render: () => selections++ }, renderList: () => lists++,
    $: () => ({ scrollTop: 1, scrollTo: () => scrolls++ }),
  });
  vm.runInContext(app('updateSelectedTalkView'), box);
  assert.equal(box.updateSelectedTalkView(), true);
  assert.deepEqual([lists, editors, previews, selections, scrolls], [0, 1, 1, 1, 1]);
}

console.log('story-edit-performance: signature, snapshot, option/name input, mutation gating, option-count cache, selection update and save payload passed');
