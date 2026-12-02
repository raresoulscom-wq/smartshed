// node frames.js <w> <h> <t1,t2,...> <prefix>  -> stills at those times, for review
const { chromium } = require('playwright');
const [w, h, times, prefix] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: +w, height: +h } });
  p.on('pageerror', e => console.log('ERR', e.message));
  await p.goto('file://' + __dirname + '/video.html');
  await p.evaluate(() => document.fonts.ready);
  for (const t of times.split(',')) {
    await p.evaluate(t => render(t), +t);
    await p.screenshot({ path: `${__dirname}/${prefix}-${t}.jpg`, type: 'jpeg', quality: 92 });
  }
  console.log(await p.evaluate(() => [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family + f.weight).join(' ')));
  await b.close();
})();
