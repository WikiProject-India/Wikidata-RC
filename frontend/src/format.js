// Turns stored edit data into text for people. No Vue, no network.

const ACTIONS = {
	'wbcreateclaim-create': 'Added statement',
	'wbsetclaim-create': 'Added statement',
	'wbsetclaim-update': 'Changed statement',
	'wbsetclaimvalue': 'Changed statement',
	'wbremoveclaims-remove': 'Removed statement',
	'wbsetreference-add': 'Added reference',
	'wbsetreference-set': 'Changed reference',
	'wbremovereferences-remove': 'Removed reference',
	'wbsetqualifier-add': 'Added qualifier',
	'wbsetqualifier-update': 'Changed qualifier',
	'wbremovequalifiers-remove': 'Removed qualifier',
	'wbsetlabel-add': 'Added label',
	'wbsetlabel-set': 'Changed label',
	'wbsetlabel-remove': 'Removed label',
	'wbsetdescription-add': 'Added description',
	'wbsetdescription-set': 'Changed description',
	'wbsetdescription-remove': 'Removed description',
	'wbsetaliases-add': 'Added alias',
	'wbsetaliases-set': 'Changed aliases',
	'wbsetaliases-update': 'Changed aliases',
	'wbsetaliases-remove': 'Removed alias',
	'wbsetlabeldescriptionaliases': 'Changed label, description or aliases',
	'wbsetsitelink-add': 'Added sitelink',
	'wbsetsitelink-add-both': 'Added sitelink',
	'wbsetsitelink-set': 'Changed sitelink',
	'wbsetsitelink-set-both': 'Changed sitelink',
	'wbsetsitelink-remove': 'Removed sitelink',
	'wbeditentity-create': 'Created item',
	'wbeditentity-create-item': 'Created item',
	'wbeditentity-update': 'Changed item',
	'wbeditentity-update-languages': 'Changed several languages',
	'wbeditentity-update-languages-short': 'Changed several languages',
	'wbeditentity-override': 'Replaced item content',
	'wbmergeitems-from': 'Merged item',
	'wbmergeitems-to': 'Merged item',
	'wbcreateredirect': 'Redirected item',
	undo: 'Undid an edit',
	restore: 'Restored an older version',
	rollback: 'Rolled back edits',
};

export function actionLabel(action) {
	if (ACTIONS[action]) return ACTIONS[action];
	if (action.startsWith('wbeditentity-create')) return 'Created item';
	if (action.startsWith('wbeditentity-statements')) return 'Changed statements';
	return action.startsWith('wbeditentity-update-languages') ? 'Changed several languages' : 'Edited item';
}

/** The readable part of an edit summary, without wiki markup. */
export function summaryText(comment) {
	return comment
		.replace(/^\/\*.*?\*\/\s*/, '')
		.replace(/\[\[(?:[^\]|]*\|)([^\]]*)\]\]/g, '$1')
		.replace(/\[\[:?(?:Property:)?([^\]]*)\]\]/g, '$1')
		.trim();
}

/** Language or site code named in summaries such as "wbsetlabel-set:1|en". */
export function summaryLanguage(comment) {
	return comment.match(/^\/\* wbset[a-z]+(?:-[a-z-]+)?:\d+\|([a-z][\w-]*) \*\//)?.[1] || '';
}

export function riskLevel(risk) {
	if (risk === null || risk === undefined) return 'none';
	if (risk >= 0.8) return 'high';
	return risk >= 0.5 ? 'medium' : 'low';
}

export const RISK_LABELS = {
	high: 'High chance of being reverted',
	medium: 'Medium chance of being reverted',
	low: 'Low chance of being reverted',
	none: 'Not scored',
};

// Neutral wording: a flag says what happened, not that it was wrong.
export const FLAGS = {
	moved: { label: 'Coordinates moved', help: 'The location moved more than 50 km.' },
	'coordinates-removed': { label: 'Coordinates removed', help: 'The item no longer has a location.' },
	blanked: { label: 'Label or description removed', help: 'A label or description was removed with nothing in its place.' },
	'sitelink-removed': { label: 'Sitelink removed', help: 'A link to a Wikipedia or another project was removed.' },
	'edit-war': { label: 'Repeated reverts', help: 'This item had 3 or more reverts in 24 hours.' },
	burst: { label: 'Many edits quickly', help: 'A new or temporary account made more than 20 edits in 10 minutes.' },
};

export function flagText(flag, edit) {
	if (flag === 'moved' && edit.moved_km) return `Moved ${edit.moved_km.toLocaleString()} km`;
	return FLAGS[flag]?.label || flag;
}

/** The batch's own page, linked in the edit summary, or ''. */
export function batchLink(comment) {
	const path = comment.match(/\[\[:?toollabs:([^|\]\s]+)/)?.[1];
	return path ? `https://iw.toolforge.org/${path.split('/').map((part) => (part === '#' ? part : encodeURIComponent(part))).join('/')}` : '';
}

export const USER_LABELS = {
	temp: 'Temporary account',
	new: 'New user',
	registered: 'Registered user',
	bot: 'Bot',
};

export function timeAgo(iso, now = Date.now()) {
	const seconds = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
	if (seconds < 60) return `${seconds}s ago`;
	if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
	if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
	return `${Math.floor(seconds / 86400)}d ago`;
}

export function sizeText(diff) {
	return diff > 0 ? `+${diff.toLocaleString('en')}` : diff.toLocaleString('en').replace('-', '−');
}

const WIKI = 'https://www.wikidata.org';
const page = (title) => `${WIKI}/wiki/${encodeURIComponent(title.replace(/ /g, '_'))}`;

export const links = {
	item: (edit) => page(edit.item),
	history: (edit) => `${page(edit.item)}?action=history`,
	diff: (edit) => `${WIKI}/w/index.php?diff=${edit.rev_id}${edit.old_rev_id ? `&oldid=${edit.old_rev_id}` : ''}`,
	contributions: (edit) => `${WIKI}/wiki/Special:Contributions/${encodeURIComponent(edit.user.replace(/ /g, '_'))}`,
	talk: (edit) => page(`User talk:${edit.user}`),
};
