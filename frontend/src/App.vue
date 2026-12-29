<template>
	<header class="top">
		<h1>Wikidata Recent Changes</h1>
		<p class="top__status" role="status">
			<span class="dot" :class="{ 'dot--on': healthy }"></span>{{ statusText }}
		</p>
		<cdx-toggle-button v-model="paused">{{ paused ? 'Paused' : 'Pause' }}</cdx-toggle-button>
	</header>
	<filter-bar :filters="filters" />
	<cdx-message v-if="error" type="error" class="notice">
		{{ error }} <cdx-button type="button" @click="retry">Try again</cdx-button>
	</cdx-message>
	<main class="main" :class="{ 'main--detail': selected }">
		<edit-list
			:edits="edits" :waiting-count="waitingCount" :selected-id="selected?.rev_id"
			:clock="clock" :loading="loading" :more="more"
			@select="selectFromList" @more="loadMore" @show-new="showWaiting" @hold="hold = $event" />
		<edit-map :edits="located" :selected="selected" @select="selected = $event" />
		<edit-detail :edit="selected" @close="selected = null" @filter-user="showUser" />
	</main>
</template>

<script setup>
import { CdxButton, CdxMessage, CdxToggleButton } from '@wikimedia/codex';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import EditDetail from './EditDetail.vue';
import EditList from './EditList.vue';
import EditMap from './EditMap.vue';
import FilterBar from './FilterBar.vue';
import { DEFAULTS } from './filters.js';
import { useEdits } from './useEdits.js';

const {
	filters, edits, located, hold, paused, loading, error, live, more, selected,
	waitingCount, showWaiting, loadMore, retry,
} = useEdits();

watch(paused, (now) => { if (!now) showWaiting(); });

async function selectFromList(edit) {
	selected.value = edit;
	// On narrow screens the map and details are above the list, so bring them into view.
	if (matchMedia('(max-width: 900px)').matches) {
		await nextTick();
		document.querySelector('.main').scrollIntoView();
	}
}

function showUser(user) {
	Object.assign(filters, DEFAULTS, { view: 'all', user, bots: true });
}

const clock = ref(Date.now());
const status = ref(null);
const healthy = computed(() => live.value && status.value !== null
	&& status.value.seconds_behind !== null && status.value.seconds_behind < 120);
const statusText = computed(() => {
	if (!live.value) return 'Connecting…';
	if (!status.value || status.value.seconds_behind === null) return 'Waiting for the first edits';
	if (!healthy.value) return `New edits are delayed by ${Math.round(status.value.seconds_behind / 60)} minutes`;
	const count = (n) => n.toLocaleString();
	return `Live: ${count(status.value.edits_last_hour)} edits in the last hour, ${count(status.value.unpatrolled_last_hour)} unpatrolled`;
});

async function refreshStatus() {
	try {
		const response = await fetch('/api/status');
		if (response.ok) status.value = await response.json();
	} catch {
		// The live connection already shows when the server can't be reached.
	}
}

let timers = [];
onMounted(() => {
	refreshStatus();
	timers = [
		setInterval(() => { clock.value = Date.now(); }, 5000),
		setInterval(refreshStatus, 30000),
	];
});
onBeforeUnmount(() => timers.forEach(clearInterval));
</script>
