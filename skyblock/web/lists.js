// The lists as the page shows them: filtered and re-ranked for the capital you typed, then cut
// to the row limits. With no capital this gives exactly what the workbook shows; the Python
// side (skyblock/lists.py) holds the same rules: capital_needs and today_selection.

// Python's order for ranked rows: rank high to low, rows without a rank last, then by action.
export function byRank(a, b) {
  if ((a.rank === null) !== (b.rank === null)) return a.rank === null ? 1 : -1;
  if (a.rank !== b.rank) return b.rank - a.rank;
  return a.action < b.action ? -1 : a.action > b.action ? 1 : 0;
}

// The first `count` rows whose prices aren't in doubt, and how many flagged rows ranked above
// the last of them (all flagged rows if none qualify). Same as lists.today_selection.
export function todaySelection(rows, count) {
  const shown = rows.filter((row) => !row.flagged).slice(0, count);
  const end = shown.length ? rows.indexOf(shown[shown.length - 1]) : rows.length;
  return { shown, skipped: rows.slice(0, end).filter((row) => row.flagged).length };
}

// {rows, more, hidden, capped, today, todaySkipped} for one exported list.
// capital: coins you can tie up, or null for no limit. forgeSlots: for the jobs note.
export function viewList(list, { capital = null, limit, todayRows = 0, forgeSlots = 7 }) {
  const kept = [];
  let hidden = 0;
  let capped = 0;
  for (const row of list.rows) {
    if (capital !== null && row.min_capital !== null && row.min_capital > capital) {
      hidden += 1;
      continue;
    }
    const view = { ...row, uncapped: row.rank, capped: false, note: null };
    if (capital !== null && row.hour_capital && capital < row.hour_capital && row.rank !== null) {
      // An hour of trading costs more than you have: the hourly capacity shrinks in proportion.
      view.rank = row.rank * (capital / row.hour_capital);
      view.values = [view.rank, ...row.values.slice(1)];
      view.capped = true;
      capped += 1;
    }
    if (list.key === "forge" && capital !== null && row.min_capital) {
      const jobs = Math.floor(capital / row.min_capital);
      if (jobs < forgeSlots) view.note = `Your capital covers ${jobs} of ${forgeSlots} jobs.`;
    }
    kept.push(view);
  }
  if (capped) kept.sort(byRank);
  const today = todayRows ? todaySelection(kept, todayRows) : { shown: [], skipped: 0 };
  return { rows: kept.slice(0, limit), more: Math.max(0, kept.length - limit), hidden, capped,
           today: today.shown, todaySkipped: today.skipped };
}
