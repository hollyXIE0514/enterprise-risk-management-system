#!/usr/bin/env node
/*
 * HAA 浏览器端到端冒烟验收。
 *
 * 依赖 Playwright（不随仓库安装）。在本机已安装时可直接运行：
 *   PLAYWRIGHT_PATH=/path/to/node_modules/playwright \
 *     node scripts/ui_smoke.mjs --book 'http://127.0.0.1:8790/#book/<报告时间戳>/'
 *
 * 也可以先执行 `npm install playwright && npx playwright install chromium`。
 * --url 默认指向独立 HAA：http://127.0.0.1:8792/
 */
import { createRequire } from 'node:module';
import { parseArgs } from 'node:util';

const require = createRequire(import.meta.url);
let chromium;
try {
  ({ chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright'));
} catch (error) {
  console.error('无法加载 Playwright。请设置 PLAYWRIGHT_PATH，或先执行 npm install playwright。');
  console.error(error.message);
  process.exit(2);
}

const { values: args } = parseArgs({
  options: {
    url: { type: 'string', default: process.env.HAA_URL || 'http://127.0.0.1:8792/' },
    book: { type: 'string', default: process.env.HAA_BOOK_URL || '' },
    headed: { type: 'boolean', default: false },
  },
});

const results = [];
const errors = [];
function check(name, ok, detail = '') {
  results.push({ name, ok: Boolean(ok), detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  ${detail}` : ''}`);
}
function watch(page) {
  page.on('pageerror', (error) => errors.push(error.message));
}

const browser = await chromium.launch({ headless: !args.headed });
const context = await browser.newContext({ viewport: { width: 1600, height: 1100 } });
const page = await context.newPage();
watch(page);

try {
  await page.goto(args.url, { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(900);

  if (await page.locator('#login-user').count()) {
    await page.fill('#login-user', 'chenke');
    await page.fill('#login-pass', 'demo1234');
    await page.getByRole('button', { name: '登录', exact: true }).click();
  }
  await page.waitForTimeout(900);
  check('HAA 账户登录', await page.locator('#global-search').count() > 0);

  const pages = [
    ['dashboard', '工作台'],
    ['inbox', '待办'],
    ['exposures', '敞口池'],
    ['relations', '套期关系'],
    ['consolidation', '主体汇总'],
    ['close', '期末关账'],
    ['disclosure', '披露包'],
    ['quality', '数据质量'],
    ['audit', '审计轨迹'],
    ['settings', '系统设置'],
  ];
  for (const [route, label] of pages) {
    errors.length = 0;
    await page.evaluate((key) => { location.hash = `#/${key}`; }, route);
    await page.waitForTimeout(450);
    const heading = (await page.locator('h1').first().innerText().catch(() => '')).trim();
    check(`页面 ${label}`, heading.includes(label) && errors.length === 0,
      errors.length ? errors[0] : heading);
  }

  const navGroups = await page.locator('.nav-group-label').allInnerTexts();
  check('导航分组',
    JSON.stringify(navGroups.slice(0, 3)) === JSON.stringify(['套期核算', '期末与报告', '审计与控制']) &&
    (navGroups.length === 3 || (navGroups.length === 4 && navGroups[3] === '高级功能 · 集团合并')),
    navGroups.join(' / '));
  check('集团合并菜单按场景显示',
    (await page.locator('.nav-item[data-view="consolidation"]').count() === 1) ===
    (navGroups.includes('高级功能 · 集团合并')));
  check('顶栏待办入口', (await page.locator('.topbar-link').innerText()).trim() === '待办');

  await page.evaluate(() => { location.hash = '#/relations'; });
  await page.waitForTimeout(500);
  await page.fill('#global-search', '不存在的关系ZZZ');
  await page.waitForTimeout(350);
  check('空状态有清除筛选', await page.locator('.empty').count() === 1 &&
    await page.getByRole('button', { name: '清除筛选', exact: true }).count() === 1);
  await page.getByRole('button', { name: '清除筛选', exact: true }).click();
  await page.waitForTimeout(450);
  check('清除筛选恢复列表', await page.locator('.empty').count() === 0 &&
    await page.locator('tbody tr').count() > 0);

  await page.evaluate(() => { location.hash = '#/relation/H-2026-031'; });
  await page.waitForTimeout(600);
  const next = await page.locator('.next-action').innerText().catch(() => '');
  check('关系详情显示下一步', next.includes('下一步') && next.length > 10, next.replace(/\s+/g, ' ').slice(0, 60));
  check('两种抵销口径分开显示', await page.getByText('当前计量抵销比率', { exact: true }).count() === 1 &&
    await page.getByText('最近测试抵销比率', { exact: true }).count() === 1);

  // 角色视角：只读/复核按钮和接口权限。
  const rolePages = {};
  for (const name of ['wangmin', 'auditor']) {
    const roleContext = await browser.newContext({ viewport: { width: 1600, height: 1100 } });
    const rolePage = await roleContext.newPage();
    watch(rolePage);
    await rolePage.goto(args.url, { waitUntil: 'domcontentloaded' });
    await rolePage.waitForTimeout(700);
    if (await rolePage.locator('#login-user').count()) {
      await rolePage.fill('#login-user', name);
      await rolePage.fill('#login-pass', 'demo1234');
      await rolePage.getByRole('button', { name: '登录', exact: true }).click();
    }
    await rolePage.waitForTimeout(700);
    rolePages[name] = rolePage;
  }
  const reviewer = rolePages.wangmin;
  const auditor = rolePages.auditor;
  await reviewer.evaluate(() => { location.hash = '#/relation/H-2026-031'; });
  await auditor.evaluate(() => { location.hash = '#/relation/H-2026-031'; });
  await page.waitForTimeout(600);
  const reviewerButtons = await reviewer.locator('.detail-head .actions button').allInnerTexts();
  const auditorButtons = await auditor.locator('.detail-head .actions button').allInnerTexts();
  check('复核员可见再平衡/终止', reviewerButtons.some((x) => x.includes('再平衡')) && reviewerButtons.some((x) => x.includes('终止')));
  check('会计不可编辑复核员操作', !(await page.locator('.detail-head .actions button').allInnerTexts()).some((x) => x.includes('终止')));
  check('审计员只读：无编辑和终止', !auditorButtons.some((x) => x === '编辑' || x.includes('终止')) &&
    !(await auditor.locator('.next-action button').count()));

  await reviewer.evaluate(() => { location.hash = '#/relation/H-2026-042'; });
  await page.evaluate(() => { location.hash = '#/relation/H-2026-042'; });
  await page.waitForTimeout(500);
  check('复核员可见待复核文档', (await reviewer.locator('.detail-head .actions button').allInnerTexts()).some((x) => x.includes('复核文档')));
  check('会计看不到复核文档按钮', !(await page.locator('.detail-head .actions button').allInnerTexts()).some((x) => x.includes('复核文档')));

  const status = async (target, path) => target.evaluate(async (url) => {
    const token = localStorage.getItem('haa_token');
    const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {}) }, body: '{}' });
    return res.status;
  }, path);
  check('接口：会计不能审批关系', await status(page, '/api/relations/H-2026-031/approve') === 403);
  check('接口：审计员不能重估', await status(auditor, '/api/relations/H-2026-031/revalue') === 403);

  await reviewer.context().close();
  await auditor.context().close();

  errors.length = 0;
  const narrowContext = await browser.newContext({ viewport: { width: 760, height: 900 } });
  const narrow = await narrowContext.newPage();
  watch(narrow);
  await narrow.goto(args.url, { waitUntil: 'domcontentloaded' });
  await narrow.waitForTimeout(700);
  if (await narrow.locator('#login-user').count()) {
    await narrow.fill('#login-user', 'auditor');
    await narrow.fill('#login-pass', 'demo1234');
    await narrow.getByRole('button', { name: '登录', exact: true }).click();
  }
  await narrow.waitForTimeout(700);
  await narrow.evaluate(() => { location.hash = '#/relation/H-2026-031'; });
  await narrow.waitForTimeout(500);
  check('窄屏审计员关系页无横向溢出',
    (await narrow.locator('h1').first().innerText()).includes('出口收汇远期结汇') &&
    await narrow.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1) &&
    errors.length === 0,
    errors.length ? errors[0] : '760px');
  await narrowContext.close();

  const errorContext = await browser.newContext({ viewport: { width: 1200, height: 900 } });
  const errorPage = await errorContext.newPage();
  await errorPage.route('**/api/**', (route) => route.abort());
  await errorPage.goto(args.url, { waitUntil: 'domcontentloaded' });
  await errorPage.waitForTimeout(900);
  const connectText = await errorPage.locator('#connect-gate').innerText().catch(() => '');
  check('服务不可用时显示排查指引', connectText.includes('可以这样处理') && connectText.includes('重试'));
  await errorContext.close();

  if (args.book) {
    errors.length = 0;
    await page.goto(args.book, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(3500);
    const frame = page.frames().find((item) => item.url().includes('?workbench='));
    check('本轮账簿 iframe 打开', Boolean(frame), frame ? frame.url() : '未找到 ?workbench= frame');
    if (frame) {
      if (await frame.getByRole('button', { name: '登录', exact: true }).count()) {
        await frame.getByRole('button', { name: '登录', exact: true }).click();
      }
      await page.waitForTimeout(1400);
      check('本轮账簿登录后显示套期关系', (await frame.locator('body').innerText()).includes('套期关系') &&
        (await frame.locator('body').innerText()).includes('个关系'));
      await frame.getByRole('link', { name: '工作台', exact: true }).click();
      await page.waitForTimeout(800);
      const heading = await frame.locator('h1').first().innerText().catch(() => '');
      check('本轮账簿 HAA 工作台可打开', heading.trim() === '工作台' && errors.length === 0,
        errors.length ? errors[0] : heading.trim());
    }
  }
} catch (error) {
  check('脚本执行', false, error.message);
} finally {
  await browser.close();
}

const failed = results.filter((item) => !item.ok);
console.log('-'.repeat(72));
console.log(`${results.length - failed.length}/${results.length} 项通过`);
process.exit(failed.length ? 1 : 0);
