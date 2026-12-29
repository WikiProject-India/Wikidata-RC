// Filters live in the page address, so a view can be bookmarked or shared.

export const DEFAULTS = {
	view: 'queue', // queue = not yet patrolled, all = every edit
	risk: '',
	kind: '',
	user: '',
	item: '',
	property: '',
	country: '',
	flag: '',
	type: '',
	language: '',
	tool: '',
	batch: '',
	located: false,
	bots: false,
	notools: false,
	noreverted: false,
	ungrouped: false, // only changes how the list looks
};

export function fromAddress(search) {
	const params = new URLSearchParams(search);
	const filters = { ...DEFAULTS };
	for (const [name, initial] of Object.entries(DEFAULTS)) {
		if (params.has(name)) {
			filters[name] = typeof initial === 'boolean' ? params.get(name) === '1' : params.get(name);
		}
	}
	return filters;
}

export function toAddress(filters) {
	const params = new URLSearchParams();
	for (const [name, initial] of Object.entries(DEFAULTS)) {
		if (filters[name] !== initial) {
			params.set(name, filters[name] === true ? '1' : filters[name]);
		}
	}
	return params.toString();
}

/** Accepts "q42", " Q42 " or a pasted Wikidata address. */
export function cleanId(text, letter) {
	return text.toUpperCase().match(new RegExp(`\\b${letter}\\d+\\b`))?.[0] || '';
}

export function cleanLanguage(text) {
	const code = text.trim().toLowerCase();
	return code.length <= 24 && /^[a-z]{2,}(-[a-z0-9]+)*$/.test(code) ? code : '';
}

export function toApi(filters) {
	const params = new URLSearchParams();
	const add = (name, value) => value && params.set(name, value);
	add('patrolled', filters.view === 'queue' && 'false');
	add('min_risk', filters.risk);
	add('user_kind', filters.kind);
	add('user', filters.user.trim());
	add('item', cleanId(filters.item, 'Q'));
	add('property', cleanId(filters.property, 'P'));
	add('country', cleanId(filters.country, 'Q'));
	add('flag', filters.flag);
	add('type', filters.type);
	add('language', cleanLanguage(filters.language));
	add('tool', filters.tool.trim());
	add('batch', filters.batch);
	add('located', filters.located && 'true');
	add('bots', filters.bots && 'true');
	add('hide_tools', filters.notools && 'true');
	add('hide_reverted', filters.noreverted && 'true');
	return params;
}
