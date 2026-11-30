// Build artifacts/submission/KAIRA_Project_Description_Submission.pdf from docs/hackathon/KAIRA_PROJECT_DESCRIPTION.md.
//
// No extra dependencies: a small Markdown-to-HTML converter (only the constructs that document uses: headings,
// paragraphs, nested bullet / numbered lists, tables, block quotes, fenced code, bold, italic, inline code) and
// Playwright Chromium (installed in apps/sunday) for page.pdf().
//
// Run from apps/sunday (so @playwright/test resolves), in Git Bash:
//   source /e/KairaStorage/kaira-env.sh && cd apps/sunday && node ../../docs/hackathon/pdf/build_pdf.mjs
// Optional arguments: [input.md] [output.pdf]. The intermediate HTML is written next to this script.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..', '..', '..');
const input = path.resolve(process.argv[2] ?? path.join(root, 'docs/hackathon/KAIRA_PROJECT_DESCRIPTION.md'));
const output = path.resolve(process.argv[3] ?? path.join(root, 'artifacts/submission/KAIRA_Project_Description_Submission.pdf'));
const htmlOut = path.join(here, 'KAIRA_Project_Description.html');

const require = createRequire(path.join(process.cwd(), 'package.json'));
const { chromium } = require('@playwright/test');

// ───────────── Markdown → HTML (minimal) ─────────────
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
function inline(s) {
  const codes = [];
  s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = esc(s)
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?=[^*\w]|$)/g, '$1<em>$2</em>');
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${esc(codes[+i])}</code>`);
}
const cells = (line) => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());

function convert(md) {
  const lines = md.replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let i = 0;
  let firstH2 = true;
  while (i < lines.length) {
    const line = lines[i];
    if (/^```/.test(line)) {
      const buf = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push(`<pre>${esc(buf.join('\n'))}</pre>`);
      continue;
    }
    let m;
    if ((m = /^(#{1,4})\s+(.*)$/.exec(line))) {
      const n = m[1].length;
      if (n === 1) out.push(`<header class="title"><h1>${inline(m[2])}</h1></header>`);
      else {
        out.push(`<h${n}${n === 2 && firstH2 ? ' class="first"' : ''}>${inline(m[2])}</h${n}>`);
        if (n === 2) firstH2 = false;
      }
      i++;
      continue;
    }
    if (/^\|/.test(line)) {
      const head = cells(line);
      i += 2; // header and separator
      const body = [];
      while (i < lines.length && /^\|/.test(lines[i])) body.push(cells(lines[i++]));
      out.push(`<table${body.length <= 6 ? ' class="keep"' : ''}><thead><tr>${head.map((h) => `<th>${inline(h)}</th>`).join('')}</tr></thead><tbody>${
        body.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>`);
      continue;
    }
    if (/^>/.test(line)) {
      const buf = [];
      while (i < lines.length && /^>/.test(lines[i])) buf.push(lines[i++].replace(/^>\s?/, ''));
      out.push(`<blockquote><p>${inline(buf.join(' '))}</p></blockquote>`);
      continue;
    }
    if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      // nested list by indentation; continuation lines are appended to the current item
      const items = [];
      while (i < lines.length && lines[i].trim() !== '' && !/^(#|\||>|```)/.test(lines[i])) {
        const l = lines[i];
        const im = /^(\s*)([-*]|\d+\.)\s+(.*)$/.exec(l);
        if (im) items.push({ indent: im[1].length, ordered: /\d/.test(im[2]), text: im[3] });
        else items[items.length - 1].text += ' ' + l.trim();
        i++;
      }
      out.push(renderList(items, 0, items.length));
      continue;
    }
    if (line.trim() === '') { i++; continue; }
    const buf = [];
    while (i < lines.length && lines[i].trim() !== '' && !/^(#|\||>|```|\s*([-*]|\d+\.)\s)/.test(lines[i])) buf.push(lines[i++].trim());
    out.push(`<p>${inline(buf.join(' '))}</p>`);
  }
  return out.join('\n');
}
function renderList(items, a, b) {
  if (a >= b) return '';
  const base = items[a].indent;
  const tag = items[a].ordered ? 'ol' : 'ul';
  let html = `<${tag}>`;
  let k = a;
  while (k < b) {
    let j = k + 1;
    while (j < b && items[j].indent > base) j++;
    html += `<li>${inline(items[k].text)}${renderList(items, k + 1, j)}</li>`;
    k = j;
  }
  return html + `</${tag}>`;
}

// ───────────── page ─────────────
const css = `
@page { size: A4; margin: 18mm 17mm 20mm 17mm; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: "Segoe UI", "Nirmala UI", "Noto Sans", Arial, sans-serif; font-size: 10pt; line-height: 1.45;
       color: #1b2330; margin: 0; }
header.title { border-bottom: 2.5px solid #2f5fd0; padding-bottom: 8pt; margin-bottom: 10pt; }
h1 { font-size: 21pt; line-height: 1.2; margin: 0; color: #12203a; letter-spacing: -0.01em; }
h2 { font-size: 13.5pt; color: #1f4bb5; margin: 16pt 0 5pt; padding-top: 4pt; border-top: 1px solid #dfe5ef;
     break-after: avoid; page-break-after: avoid; }
h2.first { border-top: none; padding-top: 0; }
h3 { font-size: 11pt; margin: 10pt 0 4pt; break-after: avoid; }
p { margin: 0 0 6pt; orphans: 3; widows: 3; }
h3 + p { break-after: avoid; page-break-after: avoid; }
ul, ol { margin: 0 0 6pt; padding-left: 16pt; }
li { margin: 0 0 2.5pt; }
li > ul, li > ol { margin-top: 2.5pt; }
strong { color: #0f1a2e; }
code { font-family: Consolas, "Cascadia Mono", monospace; font-size: 8.6pt; background: #eef2f8; border-radius: 3px;
       padding: 0 2.5px; overflow-wrap: anywhere; }
pre { font-family: Consolas, "Cascadia Mono", monospace; font-size: 7.4pt; line-height: 1.35; background: #f4f6fa;
      border: 1px solid #dfe5ef; border-radius: 4px; padding: 7pt 8pt; margin: 4pt 0 8pt; white-space: pre;
      overflow: hidden; break-inside: avoid; }
blockquote { margin: 4pt 0 8pt; padding: 5pt 9pt; border-left: 3px solid #e0a73a; background: #fdf7ea; border-radius: 0 4px 4px 0; }
blockquote p { margin: 0; font-size: 9.2pt; }
table { width: 100%; border-collapse: collapse; table-layout: auto; margin: 4pt 0 9pt; font-size: 8.6pt; line-height: 1.35; }
thead { display: table-header-group; }
th, td { border: 1px solid #d3dae6; padding: 3.5pt 5pt; text-align: left; vertical-align: top; overflow-wrap: break-word;
         word-break: normal; }
th { background: #e9eef7; color: #12203a; font-weight: 600; }
tr { break-inside: avoid; page-break-inside: avoid; }
table.keep { break-inside: avoid; page-break-inside: avoid; }
tbody tr:nth-child(even) td { background: #fafbfd; }
td code { font-size: 7.9pt; }
`;

const footer = `<div style="width:100%; font-family:'Segoe UI',Arial,sans-serif; font-size:8px; color:#6b7587; padding:0 17mm;
  display:flex; justify-content:space-between;"><span>KAIRA · Project description · India Runs on Voice (Scaler × Wispr Flow)</span>
  <span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>`;

const md = fs.readFileSync(input, 'utf8');
const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>KAIRA project description</title>
<style>${css}</style></head><body>${convert(md)}</body></html>`;
fs.writeFileSync(htmlOut, html);

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  await page.goto(pathToFileURL(htmlOut).href, { waitUntil: 'load' });
  // overflow check: any table or code block wider than the printable width is reported (and fails the build)
  await page.emulateMedia({ media: 'print' });
  await page.setViewportSize({ width: 668, height: 1000 }); // ~176 mm printable width at 96 dpi
  const wide = await page.evaluate(() => [...document.querySelectorAll('table, pre')]
    .filter((el) => el.scrollWidth > el.clientWidth + 1 || el.getBoundingClientRect().width > document.body.clientWidth + 1)
    .map((el) => `${el.tagName}: ${el.textContent.slice(0, 60)}`));
  if (wide.length) { console.error('Overflowing blocks:\n' + wide.join('\n')); process.exitCode = 1; }
  fs.mkdirSync(path.dirname(output), { recursive: true });
  await page.pdf({ path: output, format: 'A4', printBackground: true, displayHeaderFooter: true,
    headerTemplate: '<div></div>', footerTemplate: footer, preferCSSPageSize: true });
  console.log(`wrote ${output}`);
} finally {
  await browser.close();
}
