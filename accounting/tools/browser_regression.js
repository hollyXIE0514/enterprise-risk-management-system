/* 浏览器回归：Playwright 一次跑完主要页面和关键动作。 */
const { chromium } = require("/Users/yusiqi/Desktop/course/.browser/pw/node_modules/playwright-core");
const fs = require("fs");
const path = require("path");

const BASE = "http://127.0.0.1:8787";
const CHROME = process.env.HOME + "/Library/Caches/ms-playwright/chromium-1254/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing";
const OUT = path.join(__dirname, "..", "docs", "screens");

const results = [];
const consoleErrors = [];

function record(step, ok, detail) {
  results.push({ step, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${step}${detail ? " — " + detail : ""}`);
}

async function login(context, username, password = "demo1234") {
  const page = await context.newPage();
  page.on("pageerror", (e) => consoleErrors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
  page.on("dialog", (d) => d.accept());
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(800);
  if (await page.locator("#login-gate").isVisible().catch(() => false)) {
    await page.fill("#login-user", username);
    await page.fill("#login-pass", password);
    await page.click('#login-form button[type="submit"]');
    await page.waitForSelector("#login-gate", { state: "hidden", timeout: 15000 });
  }
  await page.waitForTimeout(800);
  return page;
}

async function shot(page, name) {
  await page.screenshot({ path: path.join(OUT, name), fullPage: true });
}

async function clickAndToast(page, locator, timeout = 30000) {
  await page.evaluate(() => { const t = document.querySelector("#toast"); if (t) t.textContent = ""; });
  await locator.click();
  await page.waitForFunction(
    () => { const t = document.querySelector("#toast"); return t && t.textContent.trim().length > 0; },
    { timeout }
  );
  return (await page.locator("#toast").innerText()).trim();
}

(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox", "--disable-gpu"] });

  try {
    // 1. 会计视角
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    let page = await login(ctx, "chenke");
    record("登录会计账号", await page.locator("h1").first().innerText() === "工作台");
    await shot(page, "reg-01-dashboard.png");
    record("工作台 KPI", await page.locator("text=在效套期关系").count() > 0);

    await page.goto(BASE + "/#/relations", { waitUntil: "domcontentloaded" });
    const rows = await page.locator("table tbody tr").count();
    record("关系列表", rows >= 5, `${rows} 行`);
    await shot(page, "reg-02-relations.png");

    await page.goto(BASE + "/#/relation/H-2026-007", { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "有效性" }).click();
    await page.waitForTimeout(400);
    record("有效性页异常诊断", await page.locator("text=异常诊断").count() > 0);
    await shot(page, "reg-03-effectiveness.png");

    await page.goto(BASE + "/#/relation/H-2026-031", { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "会计处理" }).click();
    await page.waitForTimeout(400);
    const gen = page.getByRole("button", { name: /生成凭证|重算凭证/ });
    if (await gen.count()) {
      const msg = await clickAndToast(page, gen, 15000);
      record("生成凭证", /已生成|草稿/.test(msg), msg);
    } else {
      record("生成凭证", false, "按钮不存在");
    }
    await shot(page, "reg-04-accounting.png");

    // 导入预览
    const csvPath = "/tmp/reg-preview.csv";
    fs.writeFileSync(csvPath, "主体,单据号,描述,类型,风险,币种,金额,单位,标的,到期日,是否极可能\n华东制造有限公司,SO-REG-1,回归预览敞口,极可能发生的预期交易,外汇风险,USD,100000,,USD/CNY,2027-09-30,是\n");
    await page.goto(BASE + "/#/exposures", { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(600);
    await page.setInputFiles("#exp-file", csvPath);
    await page.locator("#modal").waitFor({ state: "visible", timeout: 15000 });
    record("导入预览弹窗", (await page.locator("#modal-body").innerText()).includes("导入预览"));
    await shot(page, "reg-11-import-preview.png");
    await page.evaluate(() => { const t = document.querySelector("#toast"); if (t) t.textContent = ""; });
    await page.locator("#modal-submit").click();
    await page.waitForFunction(
      () => { const t = document.querySelector("#toast"); return t && t.textContent.includes("导入完成"); },
      { timeout: 20000 }
    );
    const importMsg = await page.locator("#toast").innerText();
    record("预览后确认导入", /导入完成/.test(importMsg), importMsg);

    // 附件上传
    const pdfPath = "/tmp/reg-attachment.pdf";
    fs.writeFileSync(pdfPath, "%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n");
    await page.goto(BASE + "/#/relation/H-2026-031", { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "文档与轨迹" }).click();
    await page.waitForTimeout(400);
    await page.setInputFiles("#att-file", pdfPath);
    await page.waitForTimeout(1200);
    record("附件上传", (await page.locator("body").innerText()).includes("reg-attachment.pdf"));

    // 2. 复核视角
    const ctx2 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    page = await login(ctx2, "wangmin");
    await page.goto(BASE + "/#/relation/H-2026-031", { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "会计处理" }).click();
    await page.waitForTimeout(400);
    const review = page.getByRole("button", { name: "复核凭证" });
    if (await review.count()) {
      const msg = await clickAndToast(page, review, 15000);
      record("复核凭证", /已复核/.test(msg), msg);
    } else {
      record("复核凭证", false, "按钮不存在");
    }
    record("复核后出现导出凭证", await page.getByRole("button", { name: "导出凭证" }).count() > 0);

    await page.goto(BASE + "/#/relation/H-2026-007", { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "有效性" }).click();
    await page.waitForTimeout(400);
    record("诊断建议动作", await page.getByRole("button", { name: "去再平衡" }).count() > 0);
    await shot(page, "reg-05-diagnosis-actions.png");

    await page.locator('button[data-action="terminate"]').first().click();
    await page.locator("#modal").waitFor({ state: "visible", timeout: 10000 });
    record("部分终止弹窗", await page.locator("#term-portion").isVisible());
    await shot(page, "reg-12-terminate-modal.png");
    await page.getByRole("button", { name: "取消" }).click();

    // 3. 关账（会计视角）
    const finance = await ctx.newPage();
    finance.on("dialog", (d) => d.accept());
    await finance.goto(BASE + "/#/close", { waitUntil: "domcontentloaded" });
    await finance.waitForTimeout(800);
    record("关账七项检查", await finance.locator("text=关账检查").count() > 0);
    const dry = finance.getByRole("button", { name: "试运行" });
    if ((await dry.count()) && (await dry.isEnabled())) {
      const msg = await clickAndToast(finance, dry, 30000);
      record("月末任务试运行", /试运行完成|计划/.test(msg), msg);
    } else {
      record("月末任务试运行", false, "按钮不可用");
    }
    await shot(finance, "reg-06-close.png");
    page = finance;

    // 4. 数据质量与评测
    await page.goto(BASE + "/#/quality", { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(800);
    record("导入批次卡片", await page.locator("text=导入批次").count() > 0);
    const evalBtn = page.getByRole("button", { name: "运行评测" });
    if (await evalBtn.count()) {
      const msg = await clickAndToast(page, evalBtn, 90000);
      record("运行评测", /通过/.test(msg), msg);
    } else {
      record("运行评测", false, "按钮不存在");
    }
    await shot(page, "reg-07-quality.png");

    // 5. 披露与审计
    await page.goto(BASE + "/#/disclosure", { waitUntil: "domcontentloaded" });
    record("披露九项", await page.locator("table tbody tr").count() >= 9);
    await shot(page, "reg-08-disclosure.png");

    await page.goto(BASE + "/#/audit", { waitUntil: "domcontentloaded" });
    const verify = page.getByRole("button", { name: "校验链" });
    if (await verify.count()) {
      const msg = await clickAndToast(page, verify, 15000);
      record("审计链校验", /链路完整/.test(msg), msg);
    } else {
      record("审计链校验", false, "按钮不存在");
    }

    // 6. 管理员设置
    const ctx3 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    page = await login(ctx3, "admin");
    await page.goto(BASE + "/#/settings", { waitUntil: "domcontentloaded" });
    record("系统设置页", await page.locator("text=会计主体").count() > 0);
    const newUser = page.getByRole("button", { name: "新增用户" });
    if (await newUser.count()) {
      await newUser.click();
      await page.waitForTimeout(300);
      record("新增用户弹窗", await page.locator("#nu-username").isVisible());
      await shot(page, "reg-09-settings.png");
      await page.getByRole("button", { name: "取消" }).click();
    } else {
      record("新增用户弹窗", false, "按钮不存在");
    }

    // 7. 公允价值套期向导
    page = await login(ctx, "chenke");
    await page.goto(BASE + "/#/new", { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "公允价值套期" }).click();
    await page.waitForTimeout(300);
    record("向导公允价值可选借款", await page.locator("text=新增浮动利率借款").count() > 0);
    await shot(page, "reg-10-wizard.png");
  } catch (err) {
    record("回归脚本异常", false, String(err));
  } finally {
    await browser.close();
    const report = { ranAt: new Date().toISOString(), results, consoleErrors };
    fs.writeFileSync(path.join(OUT, "regression-report.json"), JSON.stringify(report, null, 2));
    console.log(JSON.stringify(report, null, 2));
  }
})();
