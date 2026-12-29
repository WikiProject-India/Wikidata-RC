<template>
	<section class="detail" aria-label="Edit details">
		<div v-if="!edit" class="detail__empty">
			<p>Select an edit in the list or on the map to see what changed and who changed it.</p>
		</div>
		<template v-else>
			<header class="detail__head">
				<div>
					<h2 class="detail__title"><bdi>{{ edit.label || edit.item }}</bdi></h2>
					<p class="detail__about">
						<a :href="links.item(edit)" target="_blank" rel="noopener">{{ edit.item }}</a>
						<bdi v-if="edit.description">{{ edit.description }}</bdi>
					</p>
				</div>
				<cdx-button weight="quiet" type="button" aria-label="Close details" @click="$emit('close')">✕</cdx-button>
			</header>

			<p class="detail__status">
				<span class="tag" :class="{ 'tag--waiting': !edit.patrolled }">{{ edit.patrolled ? 'Patrolled' : 'Not patrolled' }}</span>
				<span v-if="edit.reverted" class="tag tag--reverted">Already reverted</span>
			</p>

			<ul v-if="edit.flags.length" class="detail__flags" aria-label="Flags">
				<li v-for="flag in edit.flags" :key="flag">
					<span class="tag tag--flag">{{ flagText(flag, edit) }}</span> {{ FLAGS[flag]?.help }}
				</li>
			</ul>

			<dl class="facts">
				<dt>Risk</dt>
				<dd>
					<risk-mark :risk="edit.risk" />
					{{ RISK_LABELS[riskLevel(edit.risk)] }}<template v-if="edit.risk !== null"> ({{ Math.round(edit.risk * 100) }}%)</template>
				</dd>
				<dt>Change</dt>
				<dd>{{ actionLabel(edit.action) }} <bdi>{{ summaryText(edit.comment) }}</bdi></dd>
				<dt>Time</dt>
				<dd>{{ new Date(edit.ts).toLocaleString() }}</dd>
				<template v-if="edit.countries.length">
					<dt>Country</dt>
					<dd><bdi>{{ edit.countries.map(countryName).join(', ') }}</bdi></dd>
				</template>
				<template v-if="edit.tool">
					<dt>Tool</dt>
					<dd>
						<a v-if="batchLink(edit.comment)" :href="batchLink(edit.comment)" target="_blank" rel="noopener">{{ toolText }}</a>
						<template v-else>{{ toolText }}</template>
					</dd>
				</template>
				<dt>User</dt>
				<dd>
					<bdi><strong>{{ edit.user }}</strong></bdi><br>
					{{ USER_LABELS[edit.user_kind] }}<template v-if="edit.user_edits !== null">, {{ edit.user_edits.toLocaleString() }} {{ edit.user_edits === 1 ? 'edit' : 'edits' }}</template><template v-if="edit.user_since">, since {{ new Date(edit.user_since).toLocaleDateString() }}</template>
				</dd>
			</dl>

			<nav class="detail__links" aria-label="Links for this edit">
				<cdx-button type="button" @click="$emit('filter-user', edit.user)">All edits by this user</cdx-button>
				<cdx-button v-if="edit.batch" type="button" @click="$emit('filter-batch', edit)">All edits in this batch</cdx-button>
				<a :href="links.diff(edit)" target="_blank" rel="noopener">Open on Wikidata</a>
				<a :href="links.history(edit)" target="_blank" rel="noopener">Item history</a>
				<a :href="links.contributions(edit)" target="_blank" rel="noopener">Contributions</a>
				<a :href="links.talk(edit)" target="_blank" rel="noopener">User talk</a>
			</nav>

			<h3>What changed</h3>
			<p v-if="!edit.old_rev_id">This edit created the item, so there is no earlier version to compare.</p>
			<p v-else-if="state === 'loading'">Loading the diff…</p>
			<p v-else-if="state === 'empty'">Wikidata shows no difference between these versions.</p>
			<p v-else-if="state === 'error'" role="alert">
				The diff could not be loaded. {{ problem }}
				<cdx-button type="button" @click="load">Try again</cdx-button>
			</p>
			<div v-show="state === 'ready'" ref="target" class="detail__diff"></div>
		</template>
	</section>
</template>

<script setup>
import { CdxButton } from '@wikimedia/codex';
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import RiskMark from './RiskMark.vue';
import { fetchDiff } from './diff.js';
import {
	FLAGS, RISK_LABELS, USER_LABELS, actionLabel, batchLink, flagText, links, riskLevel, summaryText,
} from './format.js';
import { countryName, loadNames } from './useCountries.js';

const props = defineProps({ edit: { type: Object, default: null } });
defineEmits(['close', 'filter-user', 'filter-batch']);

const toolText = computed(() => props.edit.tool + (props.edit.batch ? `, batch ${props.edit.batch}` : ''));
watch(() => props.edit?.countries, (ids) => ids && loadNames(ids), { immediate: true });

const target = ref(null);
const state = ref('');
const problem = ref('');
let request;

async function load() {
	request?.abort();
	const mine = request = new AbortController();
	state.value = '';
	if (!props.edit?.old_rev_id) return;
	state.value = 'loading';
	try {
		const content = await fetchDiff(props.edit, mine.signal);
		await nextTick();
		if (mine.signal.aborted) return;
		target.value.replaceChildren(...(content ? [content] : []));
		state.value = content ? 'ready' : 'empty';
	} catch (error) {
		if (mine.signal.aborted) return;
		problem.value = error.message;
		state.value = 'error';
	}
}

watch(() => props.edit?.rev_id, load, { immediate: true });
onBeforeUnmount(() => request?.abort());
</script>
