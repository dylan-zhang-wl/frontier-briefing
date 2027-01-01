// 验收：卡片里的字有没有超出自己的框（数字卡 .kn-i、今日数字 .numt）。中文、英文 × 电脑 1440、手机 390 都查。
// 2027-01-01 要闻第一条的数字"2024 年 6 月至 2026 年 12 月"宽 245 像素、框只有 152，压住了旁边那张卡；
// 原来的截图自检只看整页会不会横向滚动，卡片之间互相压看不出来，所以单写这一条。
// 用法：PW=<playwright 目录> node site/tools/check_cards.js "<index.html 的 file:// 地址>"
// 每种宽度、语言打一行：{"w":1440,"lang":"zh","cards":查了几张,"out":[超出的…]}；out 都空才算通过。
const { chromium } = require(process.env.PW);
const CARDS = '.kn-i, .numt';
(async () => {
  // FD_CHROME_ARGS：别的机器上 Chrome 的显卡参数（空格分开），同 check_cites.js
  const browser = await chromium.launch({ channel: 'chrome', args: (process.env.FD_CHROME_ARGS || '').split(/\s+/).filter(Boolean) });
  for (const vp of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    const page = await (await browser.newContext({ viewport: vp })).newPage();
    await page.goto(process.argv[2], { waitUntil: 'load' });
    for (const lang of ['zh', 'en']) {
      await page.evaluate((l) => { const b = document.querySelector('[data-act="lang"][data-l="' + l + '"]'); if (b) b.click(); }, lang);
      await page.waitForTimeout(1200);
      await page.evaluate(async () => { await document.fonts.ready; });
      const r = await page.evaluate((sel) => {
        const out = []; let cards = 0;
        document.querySelectorAll(sel).forEach((c) => {
          const box = c.getBoundingClientRect();
          if (box.width < 2) return;                       // 收起来的（翻页没翻到的那几页照样有大小，查得到）
          cards++;
          const k = box.width / c.offsetWidth || 1;        // 翻页时整页可能缩着：按没缩的像素算
          const w = document.createTreeWalker(c, NodeFilter.SHOW_TEXT); let n, worst = 0, text = '';
          while ((n = w.nextNode())) {
            if (!n.textContent.trim() || n.parentElement.closest('.sr')) continue;      // .sr 是只给读屏软件听的字，画面上没有
            const g = document.createRange(); g.selectNodeContents(n);
            for (const t of g.getClientRects()) {
              const d = Math.max(t.right - box.right, box.left - t.left, t.bottom - box.bottom, box.top - t.top) / k;
              if (t.width > 0 && d > worst) { worst = d; text = n.textContent.trim(); }
            }
          }
          if (worst > 1) out.push({ text: text.slice(0, 40), over: Math.round(worst), box: Math.round(box.width / k), where: (c.closest('[id]') || {}).id || '' });
        });
        return { lang: document.documentElement.lang, cards, out };
      }, CARDS);
      console.log(JSON.stringify(Object.assign({ w: vp.width }, r, { lang })));
    }
    await page.close();
  }
  await browser.close();
})();
