import { expect, test } from 'vitest';
import { cleanId, cleanLanguage, DEFAULTS, fromAddress, toAddress, toApi } from '../src/filters.js';
import { batchLink, flagText, links, riskLevel, sizeText, summaryLanguage, summaryText, timeAgo } from '../src/format.js';
import { combine, groupEdits, updateInPlace } from '../src/lists.js';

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

test('batches, and edits by one user on one item, are grouped under the newest', () => {
	const edit = (rev_id, more) => ({ rev_id, item: 'Q1', user: 'A', tool: null, batch: null, risk: null, flags: [], ...more });
	const edits = [
		edit(6, { batch: '7', tool: 'OR', item: 'Q9' }), edit(5), edit(4, { user: 'B' }),
		edit(3, { risk: 0.9, flags: ['moved'] }), edit(2, { batch: '7', tool: 'OR' }), edit(1, { batch: '7', tool: 'qs' }),
	];
	expect(groupEdits(edits).map((g) => g.edits.map((e) => e.rev_id))).toEqual([[6, 2], [5, 3], [4], [1]]);
	expect(groupEdits(edits)[1]).toMatchObject({ risk: 0.9, flagged: 1 });
	expect(groupEdits(edits, false)).toHaveLength(6);
});

test('new filters are checked before being sent', () => {
	expect([' HI ', 'pt-br', 'hindi!', '%'].map(cleanLanguage)).toEqual(['hi', 'pt-br', '', '']);
	const sent = toApi({ ...DEFAULTS, view: 'all', country: 'Q668', flag: 'any', language: 'x', ungrouped: true });
	expect(sent.toString()).toBe('country=Q668&flag=any');
});

test('batch pages and flags', () => {
	expect(batchLink('x [[:toollabs:quickstatements/#/batch/1|batch #1]]')).toBe('https://iw.toolforge.org/quickstatements/#/batch/1');
	expect(batchLink('x [[:toollabs:editgroups/b/CB/16a|details]]')).toBe('https://iw.toolforge.org/editgroups/b/CB/16a');
	expect(batchLink('#temporary_batch_1')).toBe('');
	expect(flagText('moved', { moved_km: 812 })).toBe('Moved 812 km');
});
