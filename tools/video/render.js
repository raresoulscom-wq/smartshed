// node render.js <w> <h> <name>: films video.html frame by frame, one encoded file per scene, then joins them.
const { chromium } = require('playwright');
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const [w, h, name, only] = process.argv.slice(2);
const redo = only ? only.split(',').map(Number) : null;
const FPS = 30, SCENES = [[0, 5], [5, 10.5], [10.5, 15.5], [15.5, 21.5], [21.5, 26], [26, 30]];
const dir = `${__dirname}/out-${name}`;
fs.mkdirSync(dir, { recursive: true });
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: +w, height: +h } });
  await p.goto('file://' + __dirname + '/video.html');
  await p.evaluate(() => document.fonts.ready);
  const files = [];
  for (const [i, [a, z]] of SCENES.entries()) {
    const tmp = `${dir}/scene${i}.part.mp4`, fin = `${dir}/scene${i}.mp4`;
    if (redo && !redo.includes(i)) { files.push(fin); continue; }
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'mjpeg',
      '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', String(FPS), '-f', 'mp4', tmp]);
    const done = new Promise((res, rej) => ff.on('close', c => c === 0 ? res() : rej(new Error('ffmpeg ' + c))));
    const n = Math.round((z - a) * FPS);
    for (let k = 0; k < n; k++) {
      await p.evaluate(t => render(t), a + k / FPS);
      const buf = await p.screenshot({ type: 'jpeg', quality: 92 });
      if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    }
    ff.stdin.end();
    await done;
    fs.renameSync(tmp, fin);
    files.push(fin);
    console.log(name, 'scene', i, 'done');
  }
  await b.close();
  fs.writeFileSync(`${dir}/list.txt`, files.map(f => `file '${f}'`).join('\n'));
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', `${dir}/list.txt`, '-c', 'copy', `${dir}/joined.mp4`]);
  // a silent sound track: some players and social apps expect one
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', `${dir}/joined.mp4`, '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo',
    '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '64k', '-shortest', '-movflags', '+faststart',
    `${__dirname}/smart-shed-demo-${name}.mp4`]);
  console.log('wrote', `smart-shed-demo-${name}.mp4`);
})();
