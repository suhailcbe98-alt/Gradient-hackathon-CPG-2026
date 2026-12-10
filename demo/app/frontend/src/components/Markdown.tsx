import type { ReactNode } from "react";

/** Enough Markdown for our reports and dispute packs: headings, paragraphs, lists,
 *  tables, **bold** and `code`. Text is rendered as React text, never as HTML. */
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /\*\*(.+?)\*\*|`([^`]+)`/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(m[1] !== undefined ? <b key={m.index}>{m[1]}</b> : <code key={m.index}>{m[2]}</code>);
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

export function Markdown({ text, skipTitle = false }: { text: string; skipTitle?: boolean }) {
  const lines = text.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i] ?? "";
    if (line.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && (lines[i] ?? "").startsWith("|")) rows.push(cells(lines[i++] ?? ""));
      const [head, , ...body] = rows;
      blocks.push(
        <div className="tw" key={`t${i}`}>
          <table className="wrap">
            <thead>
              <tr>{head?.map((c, j) => <th key={j}>{inline(c)}</th>)}</tr>
            </thead>
            <tbody>
              {body.map((r, k) => (
                <tr key={k}>{r.map((c, j) => <td key={j}>{inline(c)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    if (line.startsWith("- ")) {
      const items: string[] = [];
      while (i < lines.length && (lines[i] ?? "").startsWith("- ")) {
        let item = (lines[i++] ?? "").slice(2);
        while (i < lines.length && /^\s{2,}\S/.test(lines[i] ?? "")) item += " " + (lines[i++] ?? "").trim();
        items.push(item);
      }
      blocks.push(
        <ul key={`l${i}`}>
          {items.map((t, k) => <li key={k}>{inline(t)}</li>)}
        </ul>,
      );
      continue;
    }
    i++;
    if (line.startsWith("# ")) {
      if (!skipTitle) blocks.push(<h2 key={i}>{inline(line.slice(2))}</h2>);
    } else if (line.startsWith("## ")) blocks.push(<h3 key={i}>{inline(line.slice(3))}</h3>);
    else if (line.startsWith("### ")) blocks.push(<h4 key={i}>{inline(line.slice(4))}</h4>);
    else if (line.trim()) {
      let para = line;
      while (i < lines.length && (lines[i] ?? "").trim() && !/^(#|\||- )/.test(lines[i] ?? "")) para += " " + (lines[i++] ?? "").trim();
      blocks.push(<p key={i}>{inline(para)}</p>);
    }
  }
  return <div className="md">{blocks}</div>;
}
