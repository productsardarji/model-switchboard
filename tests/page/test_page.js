// Offline test of index.html: jsdom for the page, Python DuckDB for the SQL (DuckDB-WASM needs a real browser).
//   cd tests/page && npm install jsdom@24 && node test_page.js ../..
const fs = require('fs'), path = require('path'), {spawn} = require('child_process'), readline = require('readline');
const {JSDOM} = require('jsdom');
const ROOT = path.resolve(process.argv[2] || path.join(__dirname, '..', '..'));
const py = spawn('python3', [path.join(__dirname, 'bridge.py')]);
const pending = new Map(); let nid = 0;
readline.createInterface({input: py.stdout}).on('line', l => { const m = JSON.parse(l); const p = pending.get(m.id); pending.delete(m.id); m.err ? p.rej(new Error(m.err)) : p.res(m.ok); });
const call = msg => new Promise((res, rej) => { const id = ++nid; pending.set(id, {res, rej}); py.stdin.write(JSON.stringify({...msg, id}) + '\n'); });
const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8').replace('<script type="module">', '<script>');
const errors = [];
const dom = new JSDOM(html, {runScripts: 'dangerously', url: 'http://localhost/model-switchboard/', pretendToBeVisual: true,
  beforeParse(w) {
    w.__MSB_TEST_DB__ = {version: 'v1.1 (python bridge)', init: async () => {}, register: (name, text) => call({op: 'register', name, text}),
      query: sql => call({op: 'query', sql})};
    w.fetch = async f => {
      const p = path.join(ROOT, String(f).replace(/^https?:\/\/[^/]+\/model-switchboard\//, ''));
      if (!fs.existsSync(p)) return {ok: false, text: async () => ''};
      return {ok: true, text: async () => fs.readFileSync(p, 'utf8')};
    };
    w.console.error = (...a) => errors.push(a.map(String).join(' '));
  }});
const w = dom.window, $ = s => w.document.querySelector(s), $$ = s => [...w.document.querySelectorAll(s)];
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function until(f, ms = 60000) { const t = Date.now(); while (!f()) { if (Date.now() - t > ms) throw new Error('timeout'); await sleep(50); } }
let ok = 0, bad = 0;
const check = (name, cond, detail = '') => { cond ? ok++ : bad++; console.log(`${cond ? 'pass' : 'FAIL'}  ${name}${detail ? '  (' + detail + ')' : ''}`); };
async function settle() { const n = w.__MSB_DONE__ || 0; await until(() => (w.__MSB_DONE__ || 0) > n); await sleep(30); }
const slide = async (id, v) => { const s = $('#' + id); s.value = String(v); s.dispatchEvent(new w.Event('input')); await settle(); };
const tick = async (id, on) => { const c = $('#' + id); c.checked = on; c.dispatchEvent(new w.Event('change')); await settle(); };
const scoreRow = label => $$('#scoreTable tr').find(r => r.cells[0].textContent === label);
(async () => {
  try {
    await until(() => w.__MSB_READY__ || $('#answer .err'));
    check('page loads with no error', !$('#answer .err') && !errors.length, errors.join(' | ') || $('#answer').textContent);
    check('opens on v2 planner time', /0\.74 minutes per supplier email, against 5\.94 today/.test($('#answer').textContent), $('#answer').textContent);
    check('says it meets the target', /^Meets the proposed target of 1\.5/.test($('#answerSub2').textContent), $('#answerSub2').textContent);
    check('badge counts data', /108<\/b> sample emails/.test($('#badge').innerHTML), $('#badge').textContent);
    check('scorecard has 9 metrics', $$('#scoreTable tr').length === 10, String($$('#scoreTable tr').length));
    const pm = scoreRow('Planner minutes per supplier email');
    check('scorecard: v1 missed, v2 met', pm && pm.cells[4].className.includes('low') && pm.cells[5].className.includes('good'), pm && pm.textContent);
    check('scorecard note: meets every target', $('#scoreNote').textContent === 'Your setup meets every target.', $('#scoreNote').textContent);
    const q0 = $$('#queueTable tr')[1];
    check('queue: v1 had 15 supplier chases after 16 calls; yours has 15, all with questions, 0 calls',
      q0 && [1, 2, 4, 5, 6].map(i => q0.cells[i].textContent).join() === '15,16,15,15,0', q0 && q0.textContent);
    check('policy table: 9 rows plus header', $$('#policyTable tr').length === 10, String($$('#policyTable tr').length));
    check('lanes include the supplier-chase lane', $$('#laneTable tr').some(r => r.cells[0].textContent.startsWith('supplier chase')));
    check('margins list v2', $$('#marginTable tr').some(r => r.cells[0].textContent.startsWith('Switchboard v2')));

    await tick('chase_lane', false);
    check('lane off: back to v1 planner time', /1\.99 minutes per supplier email/.test($('#answer').textContent), $('#answer').textContent);
    check('lane off: misses the target', /^Misses/.test($('#answerSub2').textContent));
    check('lane off: scorecard note lists misses', /misses: .*planner minutes/.test($('#scoreNote').textContent), $('#scoreNote').textContent);
    await slide('chase_minutes', 6);
    check('quicker chases: v1 meets the target with the lane off', /^Meets/.test($('#answerSub2').textContent), $('#answerSub2').textContent);
    check('output label updates', $('#o_chase_minutes').textContent === '6 min', $('#o_chase_minutes').textContent);
    $('#reset').click(); await settle();
    check('reset brings v2 back', /0\.74 minutes/.test($('#answer').textContent) && $('#chase_lane').checked);

    await slide('chase_draft_minutes', 9);
    check('drafts that save little: v2 misses', /^Misses/.test($('#answerSub2').textContent), $('#answerSub2').textContent);
    $('#reset').click(); await settle();

    const before = $$('#policyTable tr.you')[0].cells[7].textContent;
    const btn = $('#swapTable [data-swap="easy"]');
    check('swap gate offers the easy lane', !!btn);
    btn.click(); await settle();
    const after = $$('#policyTable tr.you')[0].cells[7].textContent;
    check('swap it in lowers cost per 1,000', after !== before && $('#easy_tier').value === 'small_next', `${before} -> ${after}`);
    $('#reset').click(); await settle();

    $('[data-show="review"]').click(); await sleep(500);
    check('filter: 21 emails to the planner', $$('#runsTable [data-email]').length === 21, String($$('#runsTable [data-email]').length));
    $('#runsTable [data-email="E088"]').click(); await until(() => /E088/.test($('#emailView').textContent));
    const mails = $$('#emailView .mail');
    check('chase email shows the drafted question', /Drafted question/.test($('#emailView').textContent) && mails.length === 2
      && /^Hi Dana,\n\nThanks for letting us know about PO 4500113/.test(mails[1].textContent), mails.length ? mails[mails.length - 1].textContent.slice(0, 80) : '');
    check('chase email says supplier-chase lane', /supplier-chase lane/.test($('#emailView').textContent));
    $('#runsTable [data-email="E104"]').click(); await until(() => /E104/.test($('#emailView').textContent));
    check('bot-instruction email has no drafted question', !/Drafted question/.test($('#emailView').textContent));

    $('#runEvals').click(); await settle();
    const fails = $$('#evalTable tr').filter(r => r.textContent.includes('Fail'));
    check('all evals pass in the page', !fails.length && /passed/.test($('#evalNote').textContent), $('#evalNote').textContent + ' ' + fails.map(r => r.cells[0].textContent).join(','));
    check('chase what-if ran in the page', $$('#evalTable tr').some(r => r.cells[0].textContent === 'chase_lane_off_is_v1'));
    check('settings restored after evals', /0\.74 minutes/.test($('#answer').textContent), $('#answer').textContent);
    $('#memoBox').open = true; $('#memoBox').dispatchEvent(new w.Event('toggle')); await sleep(50);
    check('memo renders the v2 decision', /Ship switchboard v2/.test($('#memo').textContent));
    check('no console errors', !errors.length, errors.join(' | '));
  } catch (e) { check('test ran to the end', false, e.stack); }
  console.log(`${ok} of ${ok + bad} page checks pass`);
  py.kill(); process.exit(bad ? 1 : 0);
})();
