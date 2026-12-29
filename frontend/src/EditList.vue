<template>
	<section class="list" aria-label="Edits">
		<button v-if="waitingCount" class="list__new" type="button" @click="showNew">
			Show {{ waitingCount }} new {{ waitingCount === 1 ? 'edit' : 'edits' }}
		</button>
		<ol
			ref="scroller" class="list__scroll"
			@scroll.passive="update" @pointerenter="over = true" @pointerleave="over = false"
			@focusin="focused = true" @focusout="focused = false">
			<li v-for="edit in edits" :key="edit.rev_id">
				<button
					type="button" class="edit" :class="{ 'edit--selected': edit.rev_id === selectedId }"
					:aria-pressed="edit.rev_id === selectedId" @click="$emit('select', edit)">
					<risk-mark :risk="edit.risk" />
					<span class="edit__main">
						<span class="edit__title">
							<bdi>{{ edit.label || edit.item }}</bdi>
							<svg v-if="edit.lat !== null" class="edit__pin" viewBox="0 0 16 16" role="img" aria-label="On the map">
								<title>On the map</title>
								<path d="M8 1a5 5 0 0 0-5 5c0 3.7 5 9 5 9s5-5.3 5-9a5 5 0 0 0-5-5zm0 7a2 2 0 1 1 0-4 2 2 0 0 1 0 4z" />
							</svg>
						</span>
						<span class="edit__what">
							{{ actionLabel(edit.action) }}
							<template v-if="summaryLanguage(edit.comment)">({{ summaryLanguage(edit.comment) }})</template>
							<bdi class="edit__summary">{{ summaryText(edit.comment) }}</bdi>
						</span>
						<span class="edit__who">
							<bdi>{{ edit.user }}</bdi>
							<span v-if="edit.user_kind !== 'registered'" class="tag">{{ USER_LABELS[edit.user_kind] }}</span>
							<span v-if="edit.reverted" class="tag tag--reverted">Reverted</span>
							<span v-if="edit.tool" class="tag">{{ edit.tool }}</span>
						</span>
					</span>
					<span class="edit__side">
						<time :datetime="edit.ts">{{ timeAgo(edit.ts, clock) }}</time>
						<span>{{ sizeText(edit.size_diff) }}</span>
					</span>
				</button>
			</li>
			<li v-if="more" class="list__more">
				<cdx-button type="button" @click="$emit('more')">Show older edits</cdx-button>
			</li>
			<li v-if="loading" class="list__note">Loading edits…</li>
			<li v-else-if="!edits.length" class="list__note">
				No edits match these filters yet. New ones will appear here.
			</li>
		</ol>
	</section>
</template>

<script setup>
import { CdxButton } from '@wikimedia/codex';
import { ref, watch } from 'vue';
import RiskMark from './RiskMark.vue';
import { USER_LABELS, actionLabel, sizeText, summaryLanguage, summaryText, timeAgo } from './format.js';

defineProps({
	edits: { type: Array, required: true },
	waitingCount: { type: Number, required: true },
	selectedId: { type: Number, default: null },
	clock: { type: Number, required: true },
	loading: Boolean,
	more: Boolean,
});
const emit = defineEmits(['select', 'more', 'show-new', 'hold']);

// Hold new edits back while someone is pointing at, tabbing through or scrolled into the list.
const scroller = ref(null);
const over = ref(false);
const focused = ref(false);
const scrolled = ref(false);
const update = () => { scrolled.value = scroller.value.scrollTop > 8; };
watch([over, focused, scrolled], (states) => emit('hold', states.some(Boolean)));

function showNew() {
	emit('show-new');
	scroller.value.scrollTop = 0;
}
</script>
