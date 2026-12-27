export function highlightParts(text, results) {
  const ranges = results.flatMap(({ source_span: span }) => {
    const start = span ? text.indexOf(span) : -1;
    return start < 0 ? [] : [[start, start + span.length]];
  }).sort(([a], [b]) => a - b);
  let cursor = 0;
  const parts = [];
  for (const [start, end] of ranges) {
    if (start > cursor) parts.push({ text: text.slice(cursor, start) });
    if (end > cursor) parts.push({ text: text.slice(Math.max(start, cursor), end), marked: true });
    cursor = Math.max(cursor, end);
  }
  parts.push({ text: text.slice(cursor) });
  return parts;
}

export function draftCodes(results) {
  const lines = results.map(row => {
    const code = row.status === 'flagged' ? 'Withheld' :
      row.status === 'corrected' ? row.corrected_code || 'Pending' : row.matched_code;
    return `${row.category.toUpperCase()}: ${row.concept}\n${row.status || 'unreviewed'}: ${code}`;
  });
  return ['REVIEW DRAFT', ...lines].join('\n---\n');
}
