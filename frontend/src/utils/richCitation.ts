// 轻量安全 Markdown 富文本渲染（006）：先整体 HTML 转义防 XSS，再渲染标题 / 加粗 / 数字引用角标。
// 不引入重型 Markdown 库；所有替换产物均为硬编码安全标签，可安全经 v-html 渲染。

const HTML_ESCAPE: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

/** 把用户/模型文本中的危险字符转义为 HTML 实体，防止 XSS。 */
export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => HTML_ESCAPE[ch] ?? ch)
}

/** 将纯文本渲染为安全 HTML：`###` 标题、`**加粗**`、有序/无序列表、`[n]` 可点击引用角标（先转义、后替换，产物安全）。 */
export function renderRichText(raw: string): string {
  let html = escapeHtml(raw)
  html = html.replace(/^#{1,4}\s+(.+)$/gm, '<strong class="md-h">$1</strong>')
  html = html.replace(/^[-*]\s+(.+)$/gm, '<li class="md-ul">$1</li>')
  html = html.replace(/^(\d+)\.\s+(.+)$/gm, '<li class="md-ol" value="$1">$2</li>')
  html = html.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
  html = html.replace(/\[(\d{1,3})\]/g, '<button type="button" class="cite-pill" data-idx="$1">[$1]</button>')
  html = html.replace(/<\/li>\n<li/g, '</li><li')
  html = html.replace(/\n/g, '<br>')
  return html
}