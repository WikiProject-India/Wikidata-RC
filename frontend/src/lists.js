// Pure helpers for keeping edit lists in order.

/** Update edits already in the list; return those that were not there. */
export function updateInPlace(list, incoming) {
	const position = new Map(list.map((edit, index) => [edit.rev_id, index]));
	return incoming.filter((edit) => {
		if (!position.has(edit.rev_id)) return true;
		list[position.get(edit.rev_id)] = edit;
		return false;
	});
}

/**
 * Gather edits of one batch, or by one user on one item, under the newest of them.
 * Returns [{ key, batch, edits, risk, flagged }]; risk and flagged describe the hidden ones.
 */
export function groupEdits(edits, grouped = true) {
	const groups = new Map();
	for (const edit of edits) {
		let key = String(edit.rev_id);
		if (grouped) key = edit.batch ? `batch ${edit.tool} ${edit.batch}` : `item ${edit.item} ${edit.user}`;
		if (!groups.has(key)) groups.set(key, { key, batch: edit.batch, edits: [], risk: null, flagged: 0 });
		const group = groups.get(key);
		if (group.edits.length) {
			if (edit.risk !== null) group.risk = Math.max(group.risk ?? 0, edit.risk);
			group.flagged += edit.flags.length > 0;
		}
		group.edits.push(edit);
	}
	return [...groups.values()];
}

/** Combine, newest first, without repeats. Later arguments win. */
export function combine(limit, ...lists) {
	const byId = new Map(lists.flat().map((edit) => [edit.rev_id, edit]));
	return [...byId.values()].sort((a, b) => b.rev_id - a.rev_id).slice(0, limit);
}
