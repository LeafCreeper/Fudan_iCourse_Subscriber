// Offline tests: no real credentials, GitHub requests or model calls.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');
const path = require('node:path');

function client() {
  const calls = [];
  const sodium = {
    ready: Promise.resolve(), base64_variants: { ORIGINAL: 'original' },
    from_string: s => s, from_base64: s => s,
    crypto_box_seal: (value, key) => `sealed:${key}:${value}`,
    to_base64: s => s,
  };
  const context = { window: { sodium }, TextEncoder, fetch: async (url, opts) => {
    calls.push({ url, opts });
    return opts.method === 'PUT' ? {status: 204, ok: true} :
      {ok: true, json: async () => ({key: 'public', key_id: 'key-id'})};
  }};
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../frontend/js/github.js'), 'utf8'), context);
  return {github: context.window.ICS.github, calls};
}

test('valid preferences use the existing encrypted secret endpoint', async () => {
  const {github, calls} = client();
  await github.setSummaryPromptsSecret('owner', 'repo', 'fake', ' 全局 ', [{courseId: '123', prompt: ' 课程 '}]);
  assert.equal(calls.length, 2);
  assert.match(calls[1].url, /actions\/secrets\/SUMMARY_PROMPTS$/);
  const body = JSON.parse(calls[1].opts.body);
  assert.equal(body.key_id, 'key-id');
  assert.deepEqual(JSON.parse(body.encrypted_value.slice('sealed:public:'.length)), {global:'全局', courses:{123:'课程'}});
});

test('invalid, duplicate and oversized preferences cause no API call', async () => {
  const {github, calls} = client();
  await assert.rejects(github.setSummaryPromptsSecret('o','r','fake','', [{courseId:'x',prompt:'x'}]), /ID/);
  await assert.rejects(github.setSummaryPromptsSecret('o','r','fake','', [{courseId:'1',prompt:'x'},{courseId:'1',prompt:'y'}]), /重复/);
  await assert.rejects(github.setSummaryPromptsSecret('o','r','fake','中'.repeat(4001), []), /12000/);
  assert.equal(calls.length, 0);
});

test('clearing preferences writes an empty configuration; COURSE_IDS remains compatible', async () => {
  const {github, calls} = client();
  await github.setSummaryPromptsSecret('o','r','fake','', [{courseId:'',prompt:''}]);
  assert.equal(JSON.parse(calls[1].opts.body).encrypted_value, 'sealed:public:{"global":"","courses":{}}');
  const saved = await github.setCourseIdsSecret('o','r','fake',[' 123 ', '456', '']);
  assert.equal(saved, '123,456');
  assert.match(calls[3].url, /actions\/secrets\/COURSE_IDS$/);
  assert.equal(JSON.parse(calls[3].opts.body).encrypted_value, 'sealed:public:123,456');
});

function appFixture({confirmSave, owner = 'owner', fail = false}) {
  let app;
  const calls = [];
  const storage = {'ics_creds': JSON.stringify({token:'fake'}), 'ics_settings':JSON.stringify({owner:'owner',repo:'repo'})};
  const context = {
    localStorage: {getItem: key => storage[key] || null},
    document: {addEventListener: (_event, callback) => callback()},
    Alpine: {data: (_name, make) => { app = make(); }},
    ICS: {github: {setSummaryPromptsSecret: async (...args) => {
      calls.push(args); if(fail) throw new Error('mock failure');
    }}},
    confirm: () => confirmSave,
  };
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../frontend/js/app.js'), 'utf8'), context);
  app.repoOwner = owner;
  app.repoName = 'repo';
  app.summaryPromptGlobal = 'exam';
  app.addSummaryPromptCourse();
  app.summaryPromptCourses[0].courseId = '123';
  app.summaryPromptCourses[0].prompt = 'formula';
  return {app, calls};
}

test('settings save requires explicit confirmation and the saved repo', async () => {
  const cancel = appFixture({confirmSave:false});
  await cancel.app.saveSummaryPrompts();
  assert.equal(cancel.calls.length, 0);
  const other = appFixture({confirmSave:true, owner:'other'});
  await other.app.saveSummaryPrompts();
  assert.equal(other.calls.length, 0);
  assert.match(other.app.summaryPromptNote, /Save & Reload/);
  const yes = appFixture({confirmSave:true});
  await yes.app.saveSummaryPrompts();
  assert.equal(yes.calls.length, 1);
  assert.equal(yes.calls[0][3], 'exam');
  assert.equal(yes.calls[0][4][0].prompt, 'formula');
  assert.match(yes.app.summaryPromptNote, /已保存/);
  assert.equal(yes.app.summaryPromptSaving, false);
});

test('settings failure reports error and clears busy state', async () => {
  const {app} = appFixture({confirmSave:true, fail:true});
  await app.saveSummaryPrompts();
  assert.equal(app.summaryPromptNote, 'mock failure');
  assert.equal(app.summaryPromptSaving, false);
});
