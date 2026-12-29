import { expect, test } from 'vitest';
import { cleanId, DEFAULTS, fromAddress, toAddress, toApi } from '../src/filters.js';
import { links, riskLevel, sizeText, summaryLanguage, summaryText, timeAgo } from '../src/format.js';
import { combine, updateInPlace } from '../src/lists.js';

test('summaries lose wiki markup', () => {
	expect(summaryText('/* wbsetclaim-create:2||1 */ [[Property:P2541]]: [[Q824]], note')).toBe('P2541: Q824, note');
	expect(summaryText('[[:toollabs:quickstatements/#/batch/1|batch #1]]')).toBe('batch #1');
	expect(summaryText('/* undo:0||1|A */')).toBe('');
});

test('languages are found in summaries', () => {
	expect(summaryLanguage('/* wbsetdescription-add:1|ja */ x')).toBe('ja');
	expect(summaryLanguage('/* wbsetclaim-create:2||1 */ x')).toBe('');
});

test('risk levels', () => {
	expect([null, 0, 0.5, 0.8].map(riskLevel)).toEqual(['none', 'low', 'medium', 'high']);
});

test('times and sizes', () => {
	expect(timeAgo('2026-01-01T00:00:00Z', Date.parse('2026-01-01T02:05:00Z'))).toBe('2h ago');
	expect([5, 0, -1200].map(sizeText)).toEqual(['+5', '0', '−1,200']);
});

test('links escape user names', () => {
	expect(links.contributions({ user: 'A/B ?x' })).toMatch(/Contributions\/A%2FB_%3Fx$/);
});

test('filters survive a trip through the address', () => {
	const filters = { ...DEFAULTS, view: 'all', located: true, user: 'A & B' };
	expect(fromAddress(toAddress(filters))).toEqual(filters);
	expect(toAddress(DEFAULTS)).toBe('');
});

test('ids are cleaned before being sent', () => {
	expect(cleanId('https://www.wikidata.org/wiki/q42', 'Q')).toBe('Q42');
	expect(cleanId('hello', 'Q')).toBe('');
	expect(toApi({ ...DEFAULTS, item: 'nonsense' }).toString()).toBe('patrolled=false');
});

test('lists update in place and stay sorted without repeats', () => {
	const list = [{ rev_id: 3 }, { rev_id: 1 }];
	expect(updateInPlace(list, [{ rev_id: 1, risk: 1 }, { rev_id: 2 }])).toEqual([{ rev_id: 2 }]);
	expect(list[1].risk).toBe(1);
	expect(combine(2, [{ rev_id: 1 }, { rev_id: 3 }], [{ rev_id: 2 }, { rev_id: 3, a: 1 }]))
		.toEqual([{ rev_id: 3, a: 1 }, { rev_id: 2 }]);
});
