<template>
	<form class="filters" aria-label="Filter edits" @submit.prevent>
		<div class="filters__row">
			<cdx-toggle-button-group v-model="filters.view" :buttons="views" />
			<cdx-select v-model:selected="filters.country" :menu-items="countries" :menu-config="{ visibleItemLimit: 10 }" aria-label="Country" />
			<cdx-select v-model:selected="filters.flag" :menu-items="flags" aria-label="Flags" />
			<cdx-select v-model:selected="filters.risk" :menu-items="risks" aria-label="Risk" />
			<cdx-select v-model:selected="filters.kind" :menu-items="kinds" aria-label="Type of user" />
			<cdx-toggle-button v-model="open" :aria-expanded="open" aria-controls="more-filters">
				More filters<template v-if="hidden"> ({{ hidden }})</template>
			</cdx-toggle-button>
			<cdx-button v-if="filters.batch" type="button" aria-label="Stop showing only this batch" @click="filters.batch = ''; filters.tool = ''">
				Batch {{ filters.batch }} ✕
			</cdx-button>
			<cdx-button v-if="changed" weight="quiet" type="button" @click="Object.assign(filters, DEFAULTS)">Reset</cdx-button>
		</div>
		<div v-show="open" id="more-filters" class="filters__row">
			<cdx-select v-model:selected="filters.type" :menu-items="types" aria-label="Type of edit" />
			<cdx-text-input v-model="filters.user" class="filters__text" placeholder="User name" aria-label="User name" />
			<cdx-text-input
				v-model="filters.item" class="filters__text" placeholder="Item, e.g. Q42" aria-label="Item"
				:status="valid(cleanId(filters.item, 'Q'), filters.item)" />
			<cdx-text-input
				v-model="filters.property" class="filters__text" placeholder="Property, e.g. P31" aria-label="Property"
				:status="valid(cleanId(filters.property, 'P'), filters.property)" />
			<cdx-text-input
				v-model="filters.language" class="filters__text" placeholder="Language, e.g. hi" aria-label="Language code of a changed label, description or alias"
				:status="valid(cleanLanguage(filters.language), filters.language)" />
			<cdx-text-input v-model="filters.tool" class="filters__text" placeholder="Tool name" aria-label="Tool name" />
			<cdx-checkbox v-model="filters.located" inline>On the map</cdx-checkbox>
			<cdx-checkbox v-model="filters.notools" inline>Hide tools</cdx-checkbox>
			<cdx-checkbox v-model="filters.noreverted" inline>Hide reverted</cdx-checkbox>
			<cdx-checkbox v-model="filters.bots" inline>Show bots</cdx-checkbox>
			<cdx-checkbox v-model="filters.ungrouped" inline>Don’t group edits</cdx-checkbox>
		</div>
		<p v-if="filters.country && filters.view === 'all'" class="filters__hint">
			The country is only looked up for unpatrolled edits and for items on the map, so other edits are missing here.
		</p>
	</form>
</template>

<script setup>
import { CdxButton, CdxCheckbox, CdxSelect, CdxTextInput, CdxToggleButton, CdxToggleButtonGroup } from '@wikimedia/codex';
import { computed, onMounted, ref } from 'vue';
import { DEFAULTS, cleanId, cleanLanguage, toAddress } from './filters.js';
import { FLAGS } from './format.js';
import { countryName, fetchCountries, loadNames, names } from './useCountries.js';

const { filters } = defineProps({ filters: { type: Object, required: true } });
const changed = computed(() => toAddress(filters) !== '');
const valid = (cleaned, text) => (text.trim() && !cleaned ? 'error' : 'default');

const HIDDEN = ['type', 'user', 'item', 'property', 'language', 'tool', 'located', 'notools', 'noreverted', 'bots', 'ungrouped'];
const hidden = computed(() => HIDDEN.filter((name) => filters[name] !== DEFAULTS[name]).length);
const open = ref(hidden.value > 0);

const known = ref([]);
const countries = computed(() => {
	const all = [...new Set([...known.value, filters.country])]
		.filter((id) => id && (names[id] || id === filters.country)) // leave out names still loading
		.map((id) => ({ value: id, label: countryName(id) }))
		.sort((a, b) => a.label.localeCompare(b.label));
	return [{ value: '', label: 'Any country' }, ...all];
});
onMounted(async () => {
	if (filters.country) loadNames([filters.country]);
	known.value = await fetchCountries();
});

const views = [{ value: 'queue', label: 'Unpatrolled' }, { value: 'all', label: 'All edits' }];
const flags = [
	{ value: '', label: 'With or without flags' },
	{ value: 'any', label: 'Any flag' },
	...Object.entries(FLAGS).map(([value, { label }]) => ({ value, label })),
];
const risks = [
	{ value: '', label: 'Any risk' },
	{ value: '0.5', label: 'Medium or high' },
	{ value: '0.8', label: 'High only' },
];
const kinds = [
	{ value: '', label: 'All users' },
	{ value: 'temp', label: 'Temporary accounts' },
	{ value: 'new', label: 'New users' },
	{ value: 'registered', label: 'Registered users' },
];
const types = [
	{ value: '', label: 'All types of edit' },
	{ value: 'statements', label: 'Statements' },
	{ value: 'terms', label: 'Labels, descriptions, aliases' },
	{ value: 'sitelinks', label: 'Sitelinks' },
	{ value: 'items', label: 'New and merged items' },
	{ value: 'reverts', label: 'Reverts' },
];
</script>
