import { reactive } from 'vue';

// Country names in the reader's own language, straight from Wikidata.
export const names = reactive({});
const asked = new Set();

export async function loadNames(ids) {
	const missing = [...new Set(ids)].filter((id) => !asked.has(id));
	missing.forEach((id) => asked.add(id));
	const batches = [];
	for (let i = 0; i < missing.length; i += 50) batches.push(missing.slice(i, i + 50));
	await Promise.all(batches.map(async (batch) => {
		const language = navigator.language.toLowerCase();
		const params = new URLSearchParams({
			action: 'wbgetentities', ids: batch.join('|'), props: 'labels', languagefallback: '1',
			languages: [...new Set([language.split('-')[0], 'en'])].join('|'),
			format: 'json', formatversion: '2', origin: '*',
		});
		for (let attempt = 1; attempt <= 3; attempt++) {
			try {
				const { entities } = await (await fetch(`https://www.wikidata.org/w/api.php?${params}`)).json();
				for (const [id, { labels = {} }] of Object.entries(entities)) {
					const label = labels[language.split('-')[0]] || labels.en;
					names[id] = label?.value || id;
				}
				return;
			} catch {
				await new Promise((resolve) => { setTimeout(resolve, attempt * 2000); });
			}
		}
		batch.forEach((id) => {
			asked.delete(id);
			names[id] ??= id; // show the Q number until a later try works
		});
	}));
}

export const countryName = (id) => names[id] || id;

/** Countries with the most edits here, for the filter's menu. Their names arrive a little later. */
export async function fetchCountries() {
	try {
		const response = await fetch('/api/countries');
		const { countries } = await response.json();
		loadNames(countries);
		return countries;
	} catch {
		return [];
	}
}
