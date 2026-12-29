<template>
	<section class="list" aria-label="Edits">
		<button v-if="waitingCount" class="list__new" type="button" @click="showNew">
			Show {{ waitingCount }} new {{ waitingCount === 1 ? 'edit' : 'edits' }}
		</button>
		<ol
			ref="scroller" class="list__scroll"
			@scroll.passive="update" @pointerenter="over = true" @pointerleave="over = false"
			@focusin="focused = true" @focusout="focused = false">
			<li v-for="group in groups" :key="group.key">
				<edit-row :edit="group.edits[0]" :selected="group.edits[0].rev_id === selectedId" :clock="clock" @select="$emit('select', $event)" />
				<template v-if="group.edits.length > 1">
					<div v-if="opened.has(group.key)" class="group">
						<edit-row
							v-for="edit in group.edits.slice(1)" :key="edit.rev_id"
							:edit="edit" :selected="edit.rev_id === selectedId" :clock="clock" @select="$emit('select', $event)" />
					</div>
					<button type="button" class="group__toggle" :aria-expanded="opened.has(group.key)" @click="toggle(group.key)">
						<template v-if="opened.has(group.key)">Show fewer</template>
						<template v-else>
							{{ group.edits.length - 1 }} more {{ group.batch ? 'in this batch' : 'by this user on this item' }}
							<risk-mark v-if="group.risk >= 0.5" :risk="group.risk" />
							<span v-if="group.flagged" class="tag tag--flag">{{ group.flagged }} flagged</span>
						</template>
					</button>
				</template>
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
import { computed, nextTick, reactive, ref, watch } from 'vue';
import EditRow from './EditRow.vue';
import RiskMark from './RiskMark.vue';
import { groupEdits } from './lists.js';

const props = defineProps({
	edits: { type: Array, required: true },
	waitingCount: { type: Number, required: true },
	selectedId: { type: Number, default: null },
	clock: { type: Number, required: true },
	grouped: Boolean,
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

const groups = computed(() => groupEdits(props.edits, props.grouped));
const opened = reactive(new Set());
const toggle = (key) => (opened.delete(key) || opened.add(key));

/** Select the next (1) or previous (-1) visible edit. */
async function move(step) {
	const visible = groups.value.flatMap((g) => (opened.has(g.key) ? g.edits : g.edits.slice(0, 1)));
	let index = visible.findIndex((e) => e.rev_id === props.selectedId);
	if (index >= 0) {
		index += step;
	} else {
		// The selected edit has left the list, for example because it was patrolled.
		const older = props.selectedId === null ? 0 : visible.findIndex((e) => e.rev_id < props.selectedId);
		index = older < 0 ? visible.length - 1 : older + (step < 0 ? -1 : 0);
	}
	const edit = visible[Math.max(0, index)];
	if (!edit) return;
	emit('select', edit);
	await nextTick();
	scroller.value.querySelector(`[data-rev="${edit.rev_id}"]`)?.scrollIntoView({ block: 'nearest' });
}

function showNew() {
	emit('show-new');
	scroller.value.scrollTop = 0;
}

defineExpose({ move, showNew });
</script>
