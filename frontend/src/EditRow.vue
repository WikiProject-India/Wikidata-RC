<template>
	<button
		type="button" class="edit" :class="{ 'edit--selected': selected }" :data-rev="edit.rev_id"
		:aria-pressed="selected" @click="$emit('select', edit)">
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
			<span v-if="edit.flags.length" class="edit__flags">
				<span v-for="flag in edit.flags" :key="flag" class="tag tag--flag">{{ flagText(flag, edit) }}</span>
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
</template>

<script setup>
import RiskMark from './RiskMark.vue';
import { USER_LABELS, actionLabel, flagText, sizeText, summaryLanguage, summaryText, timeAgo } from './format.js';

defineProps({
	edit: { type: Object, required: true },
	selected: Boolean,
	clock: { type: Number, required: true },
});
defineEmits(['select']);
</script>
