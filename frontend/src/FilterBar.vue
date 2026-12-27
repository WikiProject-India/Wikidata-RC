<template>
	<form class="filters" aria-label="Filter edits" @submit.prevent>
		<cdx-toggle-button-group v-model="filters.view" :buttons="views" />
		<cdx-select v-model:selected="filters.risk" :menu-items="risks" aria-label="Risk" />
		<cdx-select v-model:selected="filters.kind" :menu-items="kinds" aria-label="Type of user" />
		<cdx-text-input v-model="filters.user" class="filters__text" placeholder="User name" aria-label="User name" />
		<cdx-text-input
			v-model="filters.item" class="filters__id" placeholder="Item, e.g. Q42" aria-label="Item"
			:status="valid(filters.item, 'Q')" />
		<cdx-text-input
			v-model="filters.property" class="filters__id" placeholder="Property, e.g. P31" aria-label="Property"
			:status="valid(filters.property, 'P')" />
		<cdx-checkbox v-model="filters.located" inline>On the map</cdx-checkbox>
		<cdx-checkbox v-model="filters.notools" inline>Hide tools</cdx-checkbox>
		<cdx-checkbox v-model="filters.noreverted" inline>Hide reverted</cdx-checkbox>
		<cdx-checkbox v-model="filters.bots" inline>Show bots</cdx-checkbox>
		<cdx-button v-if="changed" weight="quiet" type="button" @click="Object.assign(filters, DEFAULTS)">Reset</cdx-button>
	</form>
</template>

<script setup>
import { CdxButton, CdxCheckbox, CdxSelect, CdxTextInput, CdxToggleButtonGroup } from '@wikimedia/codex';
import { computed } from 'vue';
import { DEFAULTS, cleanId, toAddress } from './filters.js';

const { filters } = defineProps({ filters: { type: Object, required: true } });
const changed = computed(() => toAddress(filters) !== '');
const valid = (text, letter) => (text && !cleanId(text, letter) ? 'error' : 'default');

const views = [{ value: 'queue', label: 'Unpatrolled' }, { value: 'all', label: 'All edits' }];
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
</script>
