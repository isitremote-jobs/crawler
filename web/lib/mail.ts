import { initials } from "./format.ts";

// The look every email shares (1 Jan 2027): white, one plain font, real company logos, no emojis. Tables and inline
// styles because Gmail and Outlook ignore most other layout. Pictures are PNG files on our own site or the company's
// logo; mail apps don't draw SVG.
const SITE = "https://isitremote.com";
const FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif";
const INK = "#111113", MUTED = "#66666e", LINE = "#e9e9ec", ORANGE = "#e8400f";

export const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

/** `preview` is the grey line an inbox shows after the subject. */
export function mailShell({ preview, title, body, foot }: { preview: string; title?: string; body: string; foot: string }): string {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="color-scheme" content="light"></head>
<body style="margin:0;background:#ffffff;font-family:${FONT};color:${INK};-webkit-font-smoothing:antialiased">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">${esc(preview)}</div>
<div style="max-width:560px;margin:0 auto;padding:28px 20px 36px">
<a href="${SITE}" style="text-decoration:none;color:${INK};font-size:16px;font-weight:700;letter-spacing:-.01em"><img src="${SITE}/email/logo.png" width="28" height="28" alt="" style="border:0;border-radius:7px;vertical-align:middle;margin-right:9px"><span style="vertical-align:middle">IsItRemote</span></a>
${title ? `<h1 style="font-size:26px;line-height:1.22;letter-spacing:-.02em;font-weight:700;margin:28px 0 6px">${esc(title)}</h1>` : `<div style="height:24px"></div>`}
${body}
<p style="color:#8d8d95;font-size:12px;line-height:1.6;margin:32px 0 0;padding-top:16px;border-top:1px solid ${LINE}">${foot}</p>
</div></body></html>`;
}

export const mailLink = (url: string, label: string, color = "#8d8d95") => `<a href="${esc(url)}" style="color:${color};text-decoration:underline">${esc(label)}</a>`;
export const mailText = (s: string, muted = false) => `<p style="font-size:15px;line-height:1.55;margin:0 0 14px${muted ? `;color:${MUTED}` : ""}">${esc(s)}</p>`;
export const mailButton = (url: string, label: string, dark = false) =>
  `<a href="${esc(url)}" style="display:inline-block;background:${dark ? INK : ORANGE};color:#ffffff;text-decoration:none;font-size:15px;font-weight:600;line-height:20px;padding:12px 22px;border-radius:10px">${esc(label)}</a>`;

/** A company's logo, or its first letter when there is none (or only an SVG). The letter is also the picture's alt text,
 *  so an inbox that blocks pictures still shows a tidy square. */
export function mailLogo(company: string, url: string | null | undefined, size = 44): string {
  const box = `width:${size}px;height:${size}px;border:1px solid ${LINE};border-radius:${Math.round(size / 4.4)}px;text-align:center;line-height:${size}px;font-size:${Math.round(size / 2.5)}px;font-weight:600;color:${MUTED}`;
  if (url && /^https:\/\//.test(url) && !/\.svg(?:$|[?#])|[?&]format=svg/i.test(url))
    return `<img src="${esc(url)}" width="${size}" height="${size}" alt="${esc(initials(company))}" style="display:block;background:#ffffff;object-fit:contain;${box}">`;
  return `<div style="background:#f4f4f6;${box}">${esc(initials(company))}</div>`;
}

export type MailJob = { url: string; title: string; company: string; logo?: string | null; sub: string; pay?: string; tag?: string };
/** Jobs as rows between thin lines: logo, title, where, then pay. */
export const mailJobs = (jobs: MailJob[]) =>
  `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;margin:20px 0 0">${jobs
    .map(
      (j) => `<tr><td width="44" valign="top" style="padding:16px 0;border-top:1px solid ${LINE}"><a href="${esc(j.url)}" style="text-decoration:none">${mailLogo(j.company, j.logo)}</a></td>
<td valign="top" style="padding:15px 0 16px 14px;border-top:1px solid ${LINE}"><a href="${esc(j.url)}" style="color:${INK};text-decoration:none;font-size:16px;line-height:1.35;font-weight:600">${esc(j.title)}</a>
<div style="color:${MUTED};font-size:14px;line-height:1.45;margin-top:3px">${esc(j.sub)}</div>${
        j.pay || j.tag ? `\n<div style="font-size:14px;line-height:1.45;margin-top:3px;color:${MUTED}">${j.pay ? `<span style="color:${INK};font-weight:600">${esc(j.pay)}</span>` : ""}${j.pay && j.tag ? " · " : ""}${j.tag ? esc(j.tag) : ""}</div>` : ""
      }</td></tr>`,
    )
    .join("\n")}</table>`;

/** The companies behind the jobs the email leaves out: up to five logos, then the way to see them. */
export function mailMore(rest: { company: string; logo?: string | null }[], line: string, url: string, label: string): string {
  const seen = new Set<string>();
  const firms = rest.filter((r) => !seen.has(r.company) && seen.add(r.company)).sort((a, b) => Number(Boolean(b.logo)) - Number(Boolean(a.logo))).slice(0, 5);
  return `<div style="border-top:1px solid ${LINE};padding:22px 0 0">${
    firms.length ? `<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 12px"><tr>${firms.map((f) => `<td style="padding-right:8px">${mailLogo(f.company, f.logo, 36)}</td>`).join("")}</tr></table>` : ""
  }<p style="font-size:15px;line-height:1.5;margin:0 0 14px">${esc(line)}</p>${mailButton(url, label)}</div>`;
}

/** Free accounts' emails: the jobs kept for members, as grey rows. Nothing about them is looked up, so the rows say
 *  only how many there are (1 Jan 2027). */
export function mailLocked(n: number, label: string, url: string, button: string): string {
  const widths = [62, 48, 70, 55, 66, 44, 58];
  const rows = Array.from({ length: n }, (_, i) => `<tr><td width="30" style="padding:7px 0 7px 16px"><div style="width:26px;height:26px;border-radius:7px;background:#ececf0;text-align:center;line-height:26px"><img src="${SITE}/email/lock.png" width="14" height="14" alt="" style="border:0;vertical-align:middle"></div></td>
<td style="padding:7px 16px 7px 12px"><div style="height:9px;border-radius:5px;background:#e2e2e7;width:${widths[i % widths.length]}%;font-size:0;line-height:0">&nbsp;</div></td></tr>`).join("\n");
  return `<div style="background:#f6f6f8;border-radius:14px;margin:20px 0 0;padding:16px 0 18px">
<p style="font-size:15px;line-height:1.45;font-weight:600;margin:0 16px 8px">${esc(label)}</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">${rows}</table>
<div style="padding:12px 16px 0">${mailButton(url, button)}</div></div>`;
}
