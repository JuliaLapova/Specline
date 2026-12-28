/** Safe, zero-dependency Markdown renderer with strict HTML escaping (XSS-safe). */

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderInline(line: string): string {
  const tokens: string[] = [];
  const stash = (html: string): string => {
    const idx = tokens.push(html) - 1;
    return `\u0000T${idx}\u0000`;
  };

  // 1. Strip NUL bytes to avoid placeholder collisions, escape raw HTML, then protect inline code spans.
  let text = escapeHtml(line.replace(/\u0000/g, "")).replace(/`([^`]+)`/g, (_m, code: string) =>
    stash(`<code>${code}</code>`)
  );

  // 2. Parse safe http(s) links before emphasis so asterisks inside URLs are untouched.
  text = text.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s)\u0000]+)\)/g,
    (_m, label: string, url: string) => {
      const formattedLabel = label
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, "<em>$1</em>");
      return stash(`<a href="${url}" target="_blank" rel="noopener noreferrer">${formattedLabel}</a>`);
    }
  );

  // 3. Apply bold and italic emphasis on the remaining plain text.
  text = text
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*]+)\*/g, "<em>$1</em>");

  // 4. Restore stashed inline code & link HTML (loop resolves nested tokens like [`code`](url)).
  while (/\u0000T\d+\u0000/.test(text)) {
    text = text.replace(/\u0000T(\d+)\u0000/g, (_m, idx: string) => tokens[Number(idx)] ?? "");
  }
  return text;
}

export function renderMarkdown(md: string): string {
  if (!md.trim()) {
    return '<p class="md-empty">Нет содержимого</p>';
  }
  const lines = md.replace(/\r\n/g, "\n").split("\n");
  const out: string[] = [];
  let inCode = false;
  let codeLines: string[] = [];
  let inList = false;

  const closeList = () => {
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
  };

  const flushCode = () => {
    out.push(`<pre><code>${codeLines.join("\n")}</code></pre>`);
    codeLines = [];
  };

  for (const raw of lines) {
    if (raw.trim().startsWith("```")) {
      closeList();
      if (!inCode) {
        inCode = true;
        codeLines = [];
      } else {
        inCode = false;
        flushCode();
      }
      continue;
    }
    if (inCode) {
      codeLines.push(escapeHtml(raw));
      continue;
    }

    const trimmed = raw.trim();
    if (!trimmed) {
      closeList();
      continue;
    }

    const heading = trimmed.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      closeList();
      const level = heading[1].length;
      out.push(`<h${level}>${renderInline(heading[2])}</h${level}>`);
      continue;
    }

    const listItem = trimmed.match(/^[-*]\s+(.*)$/);
    if (listItem) {
      if (!inList) {
        inList = true;
        out.push("<ul>");
      }
      const checkedMatch = listItem[1].match(/^\[x\]\s+(.*)$/i);
      const uncheckedMatch = listItem[1].match(/^\[\s\]\s+(.*)$/);
      if (checkedMatch) {
        out.push(`<li><span class="md-check done">☑</span> ${renderInline(checkedMatch[1])}</li>`);
      } else if (uncheckedMatch) {
        out.push(`<li><span class="md-check">☐</span> ${renderInline(uncheckedMatch[1])}</li>`);
      } else {
        out.push(`<li>${renderInline(listItem[1])}</li>`);
      }
      continue;
    }

    if (trimmed.startsWith("> ")) {
      closeList();
      out.push(`<blockquote>${renderInline(trimmed.slice(2))}</blockquote>`);
      continue;
    }

    closeList();
    out.push(`<p>${renderInline(trimmed)}</p>`);
  }

  closeList();
  if (inCode) {
    flushCode();
  }
  return out.join("\n");
}
