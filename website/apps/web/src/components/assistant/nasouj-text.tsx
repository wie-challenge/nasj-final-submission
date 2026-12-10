import { Fragment, type ReactNode } from 'react';

// Nasouj's answers use a small Markdown subset (ai-backend profiles/base.md): **bold**,
// "- " bullets, "1. " steps and "|" tables. Rendered as React elements, never as HTML, so a
// reply can never inject markup. Anything else stays plain text.

type Piece = { id: number; text: string };
type Block =
  | { id: number; kind: 'p'; lines: Piece[] }
  | { id: number; kind: 'ul' | 'ol'; items: Piece[] }
  | { id: number; kind: 'table'; rows: { id: number; cells: Piece[] }[] };

const BULLET = /^\s*[-•*]\s+/;
const NUMBER = /^\s*\d{1,2}[.)]\s+/;
const ROW = /^\s*\|.*\|\s*$/;
const DIVIDER = /^\s*\|?[\s:|-]+\|?\s*$/;

/** Splits the answer into blocks; every block, line and cell gets its own id for React. */
function parse(text: string): Block[] {
  let next = 0;
  const piece = (value: string): Piece => ({ id: next++, text: value });
  const out: Block[] = [];
  let open = true; // a blank line ends the current paragraph or list
  for (const line of text.split('\n')) {
    const last = open ? out.at(-1) : undefined;
    open = true;
    if (!line.trim()) {
      open = false;
      continue;
    }
    if (ROW.test(line)) {
      if (DIVIDER.test(line) && last?.kind === 'table') continue;
      const cells = line
        .trim()
        .replace(/^\||\|$/g, '')
        .split('|')
        .map((cell) => piece(cell.trim()));
      const row = { id: next++, cells };
      if (last?.kind === 'table') last.rows.push(row);
      else out.push({ id: next++, kind: 'table', rows: [row] });
      continue;
    }
    const list = BULLET.test(line) ? 'ul' : NUMBER.test(line) ? 'ol' : null;
    if (list) {
      const item = piece(line.replace(list === 'ul' ? BULLET : NUMBER, ''));
      if (last?.kind === list) last.items.push(item);
      else out.push({ id: next++, kind: list, items: [item] });
      continue;
    }
    if (last?.kind === 'p') last.lines.push(piece(line));
    else out.push({ id: next++, kind: 'p', lines: [piece(line)] });
  }
  return out;
}

/** **bold** inside one line: the split puts every bold part at an odd position. */
function Inline({ text }: { text: string }) {
  const nodes: ReactNode[] = [];
  let bold = false;
  let at = 0; // the part's position in the line: a unique key
  for (const part of text.split(/\*\*([^*\n]+)\*\*/)) {
    nodes.push(bold ? <strong key={at}>{part}</strong> : <Fragment key={at}>{part}</Fragment>);
    at += part.length + 4;
    bold = !bold;
  }
  return <>{nodes}</>;
}

export function NasoujText({ text }: { text: string }) {
  return (
    <>
      {parse(text).map((block) => {
        if (block.kind === 'p')
          return (
            <p key={block.id}>
              {block.lines.map((line) => (
                <Fragment key={line.id}>
                  {line !== block.lines[0] && <br />}
                  <Inline text={line.text} />
                </Fragment>
              ))}
            </p>
          );
        if (block.kind === 'table') {
          const [head, ...rows] = block.rows;
          return (
            <div key={block.id} className="nasouj-table">
              <table>
                {head && (
                  <thead>
                    <tr>
                      {head.cells.map((cell) => (
                        <th key={cell.id}>
                          <Inline text={cell.text} />
                        </th>
                      ))}
                    </tr>
                  </thead>
                )}
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.id}>
                      {row.cells.map((cell) => (
                        <td key={cell.id}>
                          <Inline text={cell.text} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        const List = block.kind;
        return (
          <List key={block.id}>
            {block.items.map((item) => (
              <li key={item.id}>
                <Inline text={item.text} />
              </li>
            ))}
          </List>
        );
      })}
    </>
  );
}
