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

/** Combine, newest first, without repeats. Later arguments win. */
export function combine(limit, ...lists) {
	const byId = new Map(lists.flat().map((edit) => [edit.rev_id, edit]));
	return [...byId.values()].sort((a, b) => b.rev_id - a.rev_id).slice(0, limit);
}
