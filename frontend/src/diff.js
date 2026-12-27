import DOMPurify from 'dompurify';

const WIKI = 'https://www.wikidata.org';

/** Fetch a diff from Wikidata as safe page content, or null if there is nothing to show. */
export async function fetchDiff(edit, signal) {
	const params = new URLSearchParams({
		action: 'compare', fromrev: edit.old_rev_id, torev: edit.rev_id,
		format: 'json', formatversion: '2', origin: '*',
	});
	const response = await fetch(`${WIKI}/w/api.php?${params}`, { signal });
	if (response.status === 429) throw new Error('Wikidata is limiting requests. Please wait a minute.');
	if (!response.ok) throw new Error(`Wikidata answered ${response.status}.`);
	const data = await response.json();
	if (data.error) throw new Error(data.error.info);
	const rows = data.compare.body;
	if (!rows) return null;
	const content = DOMPurify.sanitize(`<table class="diff"><tbody>${rows}</tbody></table>`, {
		RETURN_DOM_FRAGMENT: true, FORBID_ATTR: ['style', 'id'], FORBID_TAGS: ['style', 'form', 'img'],
	});
	for (const link of content.querySelectorAll('a[href]')) {
		link.href = new URL(link.getAttribute('href'), WIKI).href;
		link.target = '_blank';
		link.rel = 'noopener';
	}
	// Drop the blank half of one-sided changes, so the text can use the full width.
	for (const cell of content.querySelectorAll('.diff > tbody > tr > td[colspan="2"]')) {
		if (!cell.textContent.trim()) cell.remove();
	}
	return content;
}
