const escapeHtml = (value: string) =>
  value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');

export type ActionEmailContent = {
  title: string;
  intro: string;
  label: string;
  url: string;
  note?: string;
};

/** Presentation tables and inline styles keep the message usable in email clients without CSS support. */
export function actionEmail(content: ActionEmailContent, appUrl: string) {
  const asset = (path: string) => escapeHtml(new URL(path, appUrl).href);
  const url = escapeHtml(content.url);
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeHtml(content.title)}</title></head>
<body style="margin:0;padding:0;background:#f4efe5;font-family:Arial,Helvetica,sans-serif;color:#202923;-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden">${escapeHtml(content.intro)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f4efe5"><tr><td align="center" style="padding:32px 12px">
<!--[if mso]><table role="presentation" width="600"><tr><td><![endif]-->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;background:#faf5ec;border:1px solid #d8d1c5;border-radius:20px;overflow:hidden">
<tr><td align="center" bgcolor="#103d30" style="background:#103d30;padding:30px 24px;color:#ffffff">
<a href="${escapeHtml(appUrl)}" style="text-decoration:none;color:#ffffff"><img src="${asset('/brand/nasj-logo-white.png')}" width="260" alt="NASJ | نسج — Weaving Connections, Creating Impact" style="display:block;width:100%;max-width:260px;height:auto;border:0;color:#ffffff;font-size:24px"></a>
</td></tr>
<tr><td style="height:6px;background:#c99a50;font-size:1px;line-height:6px">&nbsp;</td></tr>
<tr><td style="padding:36px 28px 28px">
<h1 style="margin:0 0 18px;font-size:28px;line-height:1.25;font-weight:700;color:#103d30">${escapeHtml(content.title)}</h1>
<p style="margin:0 0 28px;font-size:16px;line-height:1.65">${escapeHtml(content.intro)}</p>
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td align="center" bgcolor="#214838" style="background:#214838;border-radius:12px;mso-padding-alt:16px 28px">
<a href="${url}" style="display:inline-block;border:1px solid #214838;border-radius:12px;padding:16px 28px;color:#ffffff;font-size:16px;font-weight:700;line-height:1.25;text-decoration:none">${escapeHtml(content.label)}</a>
</td></tr></table>
${content.note ? `<p style="margin:28px 0 0;padding:16px;background:#f1ede5;border-radius:10px;font-size:14px;line-height:1.6;color:#626862">${escapeHtml(content.note)}</p>` : ''}
<p style="margin:26px 0 8px;font-size:13px;line-height:1.6;color:#626862">If the button does not work, open this link in your browser:</p>
<p style="margin:0;font-size:12px;line-height:1.6;word-break:break-all;overflow-wrap:anywhere"><a href="${url}" style="color:#214838;text-decoration:underline">${url}</a></p>
</td></tr>
<tr><td align="center" style="padding:12px 28px"><img src="${asset('/brand/nasj-weave.png')}" width="240" alt="" style="display:block;width:100%;max-width:240px;height:auto;border:0"></td></tr>
<tr><td align="center" style="padding:12px 24px 28px;font-size:12px;line-height:1.6;color:#626862">NASJ | <span lang="ar" dir="rtl">نسج</span><br>Weaving Connections. Creating Impact.</td></tr>
</table><!--[if mso]></td></tr></table><![endif]-->
</td></tr></table></body></html>`;
}
